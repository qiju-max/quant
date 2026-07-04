#!/usr/bin/env python3
"""
独立 A 股日线数据抓取工具 — 按"数据交付契约"往本项目中写入文件，供量化策略框架消费。

================================================================================
数据交付契约 (Data Delivery Contract)
================================================================================

目标项目根目录: /Users/jorben/Documents/Quant

1. 日线行情
   路径: data/daily/{symbol}.csv
   编码: UTF-8 CSV
   表头: date,open,high,low,close,volume
   字段:
     date   - YYYY-MM-DD
     open   - 开盘价 (数字)
     high   - 最高价 (数字)
     low    - 最低价 (数字)
     close  - 收盘价 (数字)
     volume - 成交量 (数字)
   时间范围: 最近 5 年，例如 2021-06-21 至 2026-06-21
   复权方式: 不复权 (adjust=none)

2. 行情元数据 (sidecar)
   路径: data/daily/{symbol}.csv.meta.json
   内容:
     {
       "adjust": "none",
       "created_at": "2026-06-21T22:15:46+0800",
       "end_date": "2026-06-18",
       "requested_end_date": "2026-06-21",
       "requested_start_date": "2021-06-21",
       "rows": 1211,
       "source": "tushare",
       "start_date": "2021-06-21",
       "symbol": "000001"
     }

3. 抓取流水 (manifest)
   路径: data/fetch_manifest.jsonl
   每行一条 JSON，status: success | skipped | failed
   成功示例字段: created_at, symbol, status, source, adjust, path, rows, start_date, end_date

4. 失败记录
   路径: data/fetch_failures.jsonl
   每行一条 JSON，字段: created_at, symbol, status, source, adjust, error

5. 股票基础信息 (非硬依赖)
   路径: data/stock_basic.csv
   表头: symbol,ts_code,name,market,list_date

6. 基准指数
   路径: data/benchmarks/{ts_code}.csv
   格式同日线 CSV

================================================================================
数据源

  - Tushare: 需要 .env 中的 TUSHARE_TOKEN，优先使用
  - AkShare: 免费无需 token，作为回退

================================================================================
CLI 参考 (供另一个 Agent 调用)

  # 下载最近 5 年所有 A 股日线 (不复权)
  python3 scripts/fetch_a_share.py fetch-daily \\
    --source both --start-date 20210621 --end-date 20260621 --limit 500

  # 下载指定股票
  python3 scripts/fetch_a_share.py fetch-daily \\
    --source both --symbols 000001 600519 300750 --start-date 20210621 --end-date 20260621

  # 获取股票基础信息
  python3 scripts/fetch_a_share.py fetch-metadata --source both

  # 获取基准指数
  python3 scripts/fetch_a_share.py fetch-benchmarks --start-date 20180101 --end-date 20260621

  # 查看当前数据状态
  python3 scripts/fetch_a_share.py status

  # 重试之前失败的股票
  python3 scripts/fetch_a_share.py retry-failures --source both

  # 校验已下载数据
  python3 scripts/fetch_a_share.py validate

================================================================================
交付后校验命令 (策略框架侧)

  cd /Users/jorben/Documents/Quant
  .venv/bin/python -m quant_agent.cli data-status
  .venv/bin/python -m quant_agent.cli build-universe \\
    --data-dir data/daily --output-path data/universe.csv \\
    --metadata-path data/stock_basic.csv --min-trading-days 250 \\
    --max-stale-days 45 --as-of-date 2026-06-21 --offline

================================================================================
"""

import argparse
import csv
import json
import os
import sys
import time
import traceback
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 配置与环境
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "daily"
DEFAULT_BENCHMARK_DIR = PROJECT_ROOT / "data" / "benchmarks"
DEFAULT_MANIFEST_PATH = PROJECT_ROOT / "data" / "fetch_manifest.jsonl"
DEFAULT_FAILURES_PATH = PROJECT_ROOT / "data" / "fetch_failures.jsonl"
DEFAULT_STOCK_BASIC_PATH = PROJECT_ROOT / "data" / "stock_basic.csv"


def _load_token() -> Optional[str]:
    """从项目根目录 .env 读取 TUSHARE_TOKEN。"""
    env_path = PROJECT_ROOT / ".env"
    if not env_path.exists():
        return os.environ.get("TUSHARE_TOKEN")
    for line in env_path.read_text("utf-8").splitlines():
        line = line.strip()
        if line.startswith("TUSHARE_TOKEN="):
            val = line.split("=", 1)[1].strip().strip('"').strip("'")
            if val:
                return val
    return os.environ.get("TUSHARE_TOKEN")


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

FIELD_NAMES = ["date", "open", "high", "low", "close", "volume"]
METADATA_FIELDS = ["symbol", "ts_code", "name", "market", "list_date"]


def _compact_date(value: str) -> str:
    return value.replace("-", "")


def _iso_date(value) -> str:
    text = str(value)
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text[:10]


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _plain_symbol(symbol: str) -> str:
    """去掉市场后缀，返回 6 位纯数字代码。"""
    text = str(symbol).strip()
    if "." in text:
        return text.split(".", 1)[0]
    if text.lower().startswith(("sh", "sz", "bj")):
        return text[2:]
    return text


def _ts_code(symbol: str) -> str:
    """6 位代码 → Tushare ts_code 格式。"""
    text = str(symbol).strip().upper()
    if "." in text:
        return text
    plain = _plain_symbol(text)
    if plain.startswith(("6", "9")):
        return f"{plain}.SH"
    if plain.startswith(("0", "2", "3")):
        return f"{plain}.SZ"
    if plain.startswith(("4", "8")):
        return f"{plain}.BJ"
    return text


def _is_a_share_code(symbol: str) -> bool:
    plain = _plain_symbol(symbol)
    return len(plain) == 6 and plain[0] in {"0", "2", "3", "4", "6", "8", "9"}


def _records(df) -> List[dict]:
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        return df.to_dict("records")
    return list(df)


def _clean_rows(rows: List[dict]) -> List[dict]:
    clean = []
    for row in rows:
        try:
            clean.append({
                "date": row["date"],
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
                "volume": float(row["volume"]),
            })
        except (TypeError, ValueError, KeyError):
            continue
    return sorted(clean, key=lambda item: item["date"])


def _csv_coverage(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        with path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            dates = [row["date"] for row in reader if row.get("date")]
    except (OSError, KeyError):
        return None
    if not dates:
        return None
    dates.sort()
    return {"rows": len(dates), "start_date": dates[0], "end_date": dates[-1]}


def _covers_range(existing: dict, requested_start: str, requested_end: str) -> bool:
    req_start = _iso_date(requested_start)
    req_end = _iso_date(requested_end)
    ex_start = existing["start_date"]
    ex_end = existing["end_date"]
    # Existing must start at or before requested start (with 7-day tolerance)
    if ex_start > req_start and _date_gap(req_start, ex_start) > 7:
        return False
    return ex_end >= req_end or (0 <= _date_gap(ex_end, req_end) <= 7)


def _date_gap(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _write_daily_csv(path: Path, rows: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELD_NAMES)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_meta(path: Path, record: dict) -> None:
    sidecar = path.with_suffix(path.suffix + ".meta.json")
    with sidecar.open("w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2, sort_keys=True)


# ---------------------------------------------------------------------------
# 数据源封装
# ---------------------------------------------------------------------------

def _import_akshare():
    """导入 akshare，同时清理可能干扰 eastmoney API 的代理环境变量。"""
    # 临时清除代理 — socks5 代理会阻断 push2his.eastmoney.com
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy",
                "ALL_PROXY", "all_proxy"):
        os.environ.pop(key, None)
    try:
        import akshare as ak
        return ak
    except ImportError:
        raise ImportError("需要 akshare，请执行: pip install akshare>=1.16.0")


def _import_tushare():
    try:
        import tushare as ts
        return ts
    except ImportError:
        raise ImportError("需要 tushare，请执行: pip install tushare>=1.2.89")


def _get_tushare_pro(token: Optional[str] = None):
    """获取 tushare pro API 实例。"""
    ts = _import_tushare()
    tok = token or _load_token()
    if not tok:
        raise ValueError("缺少 TUSHARE_TOKEN，请在 .env 中设置或通过环境变量传入")
    return ts.pro_api(tok)


# --- 股票列表 ---

def fetch_stock_list_akshare() -> List[dict]:
    """通过 AkShare 获取当前上市 A 股列表。"""
    ak = _import_akshare()
    df = ak.stock_zh_a_spot_em()
    stocks = []
    for row in _records(df):
        symbol = str(row.get("代码") or row.get("code") or row.get("symbol") or "")
        name = str(row.get("名称") or row.get("name") or "")
        if not _is_a_share_code(symbol):
            continue
        plain = _plain_symbol(symbol)
        stocks.append({
            "symbol": plain,
            "ts_code": _ts_code(symbol),
            "name": name,
            "market": "",
            "list_date": "",
        })
    return stocks


def fetch_stock_list_tushare(token: Optional[str] = None) -> List[dict]:
    """通过 Tushare 获取当前上市 A 股列表。"""
    pro = _get_tushare_pro(token)
    df = pro.stock_basic(
        exchange="", list_status="L",
        fields="ts_code,symbol,name,market,list_date",
    )
    stocks = []
    for row in _records(df):
        ts_code = str(row.get("ts_code") or "")
        if not _is_a_share_code(ts_code):
            continue
        plain = _plain_symbol(ts_code)
        stocks.append({
            "symbol": plain,
            "ts_code": ts_code,
            "name": str(row.get("name") or ""),
            "market": str(row.get("market") or ""),
            "list_date": _iso_date(row.get("list_date") or ""),
        })
    return stocks


# --- 日线数据 ---

def _symbol_to_sina(symbol: str) -> str:
    """6 位代码 → SINA 格式 (sh600519 / sz000001)。"""
    plain = _plain_symbol(symbol)
    if plain.startswith(("6", "9")):
        return f"sh{plain}"
    if plain.startswith(("0", "2", "3")):
        return f"sz{plain}"
    if plain.startswith(("4", "8")):
        return f"bj{plain}"
    return f"sz{plain}"


def fetch_daily_akshare(
    symbol: str, start_date: str, end_date: str, adjust: str = ""
) -> List[dict]:
    """
    通过 AkShare 下载单只股票日线数据。
    使用 stock_zh_a_daily (SINA 源)，该接口兼容 LibreSSL/代理环境。
    """
    ak = _import_akshare()
    sina_symbol = _symbol_to_sina(symbol)
    df = ak.stock_zh_a_daily(
        symbol=sina_symbol,
        start_date=_compact_date(start_date),
        end_date=_compact_date(end_date),
        adjust=adjust or "",
    )
    if df is None or len(df) == 0:
        raise ValueError(f"SINA 返回空数据，该股票可能已退市或代码不存在")
    rows = []
    for row in _records(df):
        rows.append({
            "date": _iso_date(row.get("date")),
            "open": row.get("open"),
            "high": row.get("high"),
            "low": row.get("low"),
            "close": row.get("close"),
            "volume": row.get("volume"),
        })
    return _clean_rows(rows)


def fetch_daily_tushare(
    symbol: str, start_date: str, end_date: str, adjust: str = "",
    token: Optional[str] = None,
) -> List[dict]:
    """通过 Tushare 下载单只股票日线数据。"""
    ts = _import_tushare()
    pro = _get_tushare_pro(token)
    ts_code = _ts_code(symbol)
    if adjust:
        df = ts.pro_bar(
            api=pro, ts_code=ts_code, adj=adjust,
            start_date=_compact_date(start_date),
            end_date=_compact_date(end_date),
        )
    else:
        df = pro.daily(
            ts_code=ts_code,
            start_date=_compact_date(start_date),
            end_date=_compact_date(end_date),
        )
    rows = []
    for row in _records(df):
        rows.append({
            "date": _iso_date(row.get("trade_date")),
            "open": row.get("open"),
            "high": row.get("high"),
            "low": row.get("low"),
            "close": row.get("close"),
            "volume": row.get("vol") or row.get("volume"),
        })
    return _clean_rows(rows)


# --- 指数数据 ---

def fetch_index_tushare(
    ts_code: str, start_date: str, end_date: str,
    token: Optional[str] = None,
) -> List[dict]:
    """通过 Tushare 下载基准指数日线。注意: 免费 token 的 index_daily 限制为 5次/天。"""
    pro = _get_tushare_pro(token)
    df = pro.index_daily(
        ts_code=ts_code,
        start_date=_compact_date(start_date),
        end_date=_compact_date(end_date),
    )
    rows = []
    for row in _records(df):
        rows.append({
            "date": _iso_date(row.get("trade_date")),
            "open": row.get("open"),
            "high": row.get("high"),
            "low": row.get("low"),
            "close": row.get("close"),
            "volume": row.get("vol") or 0,
        })
    return _clean_rows(rows)


# 指数 ts_code → AkShare symbol 映射 (常用基准指数)
_INDEX_AKSHARE_MAP = {
    "000300.SH": "sh000300",   # 沪深300
    "000905.SH": "sh000905",   # 中证500
    "000852.SH": "sh000852",   # 中证1000
    "000001.SH": "sh000001",   # 上证指数
    "399001.SZ": "sz399001",   # 深证成指
    "399006.SZ": "sz399006",   # 创业板指
    "000016.SH": "sh000016",   # 上证50
    "000688.SH": "sh000688",   # 科创50
}


def fetch_index_akshare(
    ts_code: str, start_date: str, end_date: str,
) -> List[dict]:
    """通过 AkShare 下载基准指数日线 (Tushare 限流时的回退，使用新浪源)。"""
    ak = _import_akshare()
    akshare_symbol = _INDEX_AKSHARE_MAP.get(ts_code)
    if akshare_symbol is None:
        raise ValueError(f"不支持的指数代码: {ts_code}，目前仅支持 {list(_INDEX_AKSHARE_MAP.keys())}")
    # stock_zh_index_daily 使用新浪源，不受 eastmoney proxy 影响
    df = ak.stock_zh_index_daily(symbol=akshare_symbol)
    rows = []
    for row in _records(df):
        d = _iso_date(row.get("date"))
        o = row.get("open")
        h = row.get("high")
        l = row.get("low")
        c = row.get("close")
        v = row.get("volume")
        if d and o is not None:
            rows.append({"date": d, "open": o, "high": h, "low": l, "close": c, "volume": v or 0})
    # 按日期筛选
    req_start = _compact_date(start_date)
    req_end = _compact_date(end_date)
    filtered = [r for r in rows if req_start <= _compact_date(r["date"]) <= req_end]
    return _clean_rows(filtered if filtered else rows)


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def cmd_fetch_daily(
    source: str,
    output_dir: Path,
    start_date: str,
    end_date: str,
    adjust: str = "",
    limit: int = 100,
    symbols: Optional[List[str]] = None,
    sleep_seconds: float = 0.5,
    token: Optional[str] = None,
    force: bool = False,
    min_rows: int = 80,
    quiet: bool = False,
) -> dict:
    """
    抓取 A 股日线数据，写入 data/daily/ 目录。

    行为:
    - 若已有 CSV 且覆盖请求的日期区间，自动跳过 (除非 --force)
    - 每次请求间 sleep sleep_seconds 秒，避免触发 API 限流
    - 每只股票写 .csv 和 .csv.meta.json 两个文件
    - 抓取流水写入 data/fetch_manifest.jsonl
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = PROJECT_ROOT / "data" / "fetch_manifest.jsonl"
    failures_path = PROJECT_ROOT / "data" / "fetch_failures.jsonl"

    # 获取标的列表
    if symbols:
        target_symbols = [_plain_symbol(s) for s in symbols]
    else:
        if not quiet:
            print("📊 获取股票列表...", file=sys.stderr)
        target_symbols = _get_symbol_list(source, limit, token)

    target_symbols = target_symbols[:limit]
    n_total = len(target_symbols)

    succeeded, skipped, failed = 0, 0, 0
    failure_details: List[dict] = []

    for i, symbol in enumerate(target_symbols):
        plain = _plain_symbol(symbol)
        csv_path = output_dir / f"{plain}.csv"
        started_at = _timestamp()

        # 断点续跑：跳过已有覆盖的 CSV
        existing = _csv_coverage(csv_path)
        if not force and existing and existing["rows"] >= min_rows and _covers_range(existing, start_date, end_date):
            skipped += 1
            _append_jsonl(manifest_path, {
                "created_at": started_at,
                "symbol": plain,
                "status": "skipped",
                "reason": "existing_csv_covers_requested_range",
                "path": str(csv_path),
                **existing,
            })
            if not quiet:
                _progress(i + 1, n_total, "⏭ 跳过", f"{plain} (已有数据)")
            continue

        # 抓取
        try:
            rows = _fetch_one_stock(source, symbol, start_date, end_date, adjust, token)
            if len(rows) < min_rows:
                raise ValueError(f"行数不足: {len(rows)} < {min_rows}")

            # 写入
            _write_daily_csv(csv_path, rows)
            _write_meta(csv_path, {
                "created_at": started_at,
                "symbol": plain,
                "source": source if source != "both" else _actual_source(source, symbol, token),
                "adjust": adjust or "none",
                "requested_start_date": _iso_date(start_date),
                "requested_end_date": _iso_date(end_date),
                "rows": len(rows),
                "start_date": rows[0]["date"],
                "end_date": rows[-1]["date"],
            })

            succeeded += 1
            _append_jsonl(manifest_path, {
                "created_at": started_at,
                "symbol": plain,
                "status": "success",
                "source": source,
                "adjust": adjust or "none",
                "path": str(csv_path),
                "rows": len(rows),
                "start_date": rows[0]["date"],
                "end_date": rows[-1]["date"],
            })
            if not quiet:
                _progress(i + 1, n_total, "✅ 成功", f"{plain} ({len(rows)} 行)")

        except Exception as exc:
            failed += 1
            error_str = repr(exc)
            failure_record = {
                "created_at": started_at,
                "symbol": plain,
                "status": "failed",
                "source": source,
                "adjust": adjust or "none",
                "error": error_str,
            }
            failure_details.append(failure_record)
            _append_jsonl(manifest_path, failure_record)
            _append_jsonl(failures_path, failure_record)
            if not quiet:
                _progress(i + 1, n_total, "❌ 失败", f"{plain}: {error_str[:80]}")

        time.sleep(sleep_seconds)

    summary = {
        "source": source,
        "requested": n_total,
        "succeeded": succeeded,
        "skipped": skipped,
        "failed": failed,
        "output_dir": str(output_dir),
        "manifest_path": str(manifest_path),
        "failures_path": str(failures_path),
    }
    if not quiet:
        print(f"\n{'='*60}", file=sys.stderr)
        print(f"完成: {succeeded} 成功 / {skipped} 跳过 / {failed} 失败 (共 {n_total})", file=sys.stderr)
    return summary


def cmd_fetch_metadata(
    source: str,
    output_path: Path,
    token: Optional[str] = None,
    quiet: bool = False,
) -> dict:
    """
    抓取 A 股股票基础信息，写入 data/stock_basic.csv。
    优先 Tushare（含 list_date），失败则回退 AkShare。
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows: List[dict] = []

    # 尝试 Tushare
    if source in ("tushare", "both"):
        try:
            rows = fetch_stock_list_tushare(token)
            if rows:
                _write_stock_basic(output_path, rows)
                if not quiet:
                    print(f"📋 Stock basic: {len(rows)} 只 (via Tushare)", file=sys.stderr)
                return {"source": "tushare", "rows": len(rows), "path": str(output_path)}
        except Exception as exc:
            if not quiet:
                print(f"⚠️  Tushare stock_basic 失败: {exc}，回退 AkShare...", file=sys.stderr)
            if source == "tushare":
                raise

    # 回退 AkShare
    rows = fetch_stock_list_akshare()
    _write_stock_basic(output_path, rows)
    if not quiet:
        print(f"📋 Stock basic: {len(rows)} 只 (via AkShare)", file=sys.stderr)
    return {"source": "akshare", "rows": len(rows), "path": str(output_path)}


def cmd_fetch_benchmarks(
    output_dir: Path,
    start_date: str,
    end_date: str,
    ts_codes: Optional[List[str]] = None,
    source: str = "tushare",
    sleep_seconds: float = 65.0,
    token: Optional[str] = None,
    quiet: bool = False,
) -> dict:
    """
    下载基准指数日线数据。
    默认: 沪深300 (000300.SH), 中证500 (000905.SH), 中证1000 (000852.SH)
    source: tushare | akshare | both (优先 Tushare，失败回退 AkShare)
    注意: Tushare 免费 token 的 index_daily 限制为 5次/天，建议 'both' 模式。
    """
    if ts_codes is None:
        ts_codes = ["000300.SH", "000905.SH", "000852.SH"]
    output_dir.mkdir(parents=True, exist_ok=True)

    results, failures = [], []
    for ts_code in ts_codes:
        csv_path = output_dir / f"{ts_code}.csv"
        actual_source = "unknown"
        try:
            rows = _fetch_index_with_fallback(source, ts_code, start_date, end_date, token)
            actual_source = rows[0].get("_source", source) if rows else source
            if len(rows) < 2:
                raise ValueError(f"指数数据行数不足: {len(rows)}")
            # Remove internal _source marker before writing
            clean = [{k: v for k, v in r.items() if k != "_source"} for r in rows]
            _write_daily_csv(csv_path, clean)
            _write_meta(csv_path, {
                "created_at": _timestamp(),
                "symbol": ts_code,
                "source": actual_source,
                "adjust": "index",
                "requested_start_date": _iso_date(start_date),
                "requested_end_date": _iso_date(end_date),
                "rows": len(clean),
                "start_date": clean[0]["date"],
                "end_date": clean[-1]["date"],
            })
            results.append({
                "ts_code": ts_code, "rows": len(clean),
                "source": actual_source, "path": str(csv_path),
            })
            if not quiet:
                print(f"✅ {ts_code}: {len(clean)} 行 via {actual_source} ({clean[0]['date']} → {clean[-1]['date']})", file=sys.stderr)
        except Exception as exc:
            failures.append({"ts_code": ts_code, "source": actual_source, "error": repr(exc)})
            if not quiet:
                print(f"❌ {ts_code}: {exc}", file=sys.stderr)
        time.sleep(sleep_seconds)

    return {
        "requested": len(ts_codes),
        "succeeded": len(results),
        "failed": len(failures),
        "results": results,
        "failures": failures,
    }


def _fetch_index_with_fallback(
    source: str, ts_code: str, start_date: str, end_date: str,
    token: Optional[str] = None,
) -> List[dict]:
    """抓取指数，source='both' 时优先 Tushare 回退 AkShare。"""
    if source == "akshare":
        rows = fetch_index_akshare(ts_code, start_date, end_date)
        for r in rows:
            r["_source"] = "akshare"
        return rows
    if source == "tushare":
        rows = fetch_index_tushare(ts_code, start_date, end_date, token)
        for r in rows:
            r["_source"] = "tushare"
        return rows

    # both: try tushare first
    tushare_error = None
    try:
        rows = fetch_index_tushare(ts_code, start_date, end_date, token)
        for r in rows:
            r["_source"] = "tushare"
        return rows
    except Exception as exc:
        tushare_error = exc
    try:
        rows = fetch_index_akshare(ts_code, start_date, end_date)
        for r in rows:
            r["_source"] = "akshare"
        return rows
    except Exception as exc:
        raise RuntimeError(f"Tushare: {tushare_error!r}; AkShare: {exc!r}") from exc


def cmd_retry_failures(
    source: str,
    output_dir: Path,
    start_date: str,
    end_date: str,
    adjust: str = "",
    sleep_seconds: float = 0.5,
    token: Optional[str] = None,
    min_rows: int = 80,
    quiet: bool = False,
) -> dict:
    """重试 fetch_failures.jsonl 中记录的失败股票。"""
    failures_path = PROJECT_ROOT / "data" / "fetch_failures.jsonl"
    if not failures_path.exists():
        if not quiet:
            print("没有失败记录，无需重试", file=sys.stderr)
        return {"retried": 0, "succeeded": 0, "failed": 0}

    failed_symbols = []
    with failures_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                failed_symbols.append(rec.get("symbol", ""))
            except json.JSONDecodeError:
                continue

    # 去重
    seen = set()
    unique = []
    for s in failed_symbols:
        if s and s not in seen:
            seen.add(s)
            unique.append(s)

    if not quiet:
        print(f"🔁 重试 {len(unique)} 只之前失败的股票...", file=sys.stderr)

    return cmd_fetch_daily(
        source=source, output_dir=output_dir,
        start_date=start_date, end_date=end_date, adjust=adjust,
        limit=len(unique), symbols=unique,
        sleep_seconds=sleep_seconds, token=token,
        force=True, min_rows=min_rows, quiet=quiet,
    )


def cmd_status(quiet: bool = False) -> dict:
    """查看当前数据落库状态。"""
    daily_dir = DEFAULT_DATA_DIR
    benchmark_dir = DEFAULT_BENCHMARK_DIR
    manifest_path = DEFAULT_MANIFEST_PATH
    failures_path = DEFAULT_FAILURES_PATH

    # 日线
    csv_paths = sorted(daily_dir.glob("*.csv")) if daily_dir.exists() else []
    meta_paths = sorted(daily_dir.glob("*.csv.meta.json")) if daily_dir.exists() else []
    csv_ranges = []
    for p in csv_paths:
        cov = _csv_coverage(p)
        if cov:
            csv_ranges.append(cov)
    row_counts = [r["rows"] for r in csv_ranges] if csv_ranges else [0]

    # 基准
    bench_csvs = sorted(benchmark_dir.glob("*.csv")) if benchmark_dir.exists() else []

    # 清单
    manifest_records = _read_jsonl(manifest_path)
    status_counts: Dict[str, int] = {}
    for r in manifest_records:
        st = r.get("status", "unknown")
        status_counts[st] = status_counts.get(st, 0) + 1

    # 失败
    failure_records = _read_jsonl(failures_path)

    # stock_basic
    sb_path = DEFAULT_STOCK_BASIC_PATH
    sb_rows = 0
    if sb_path.exists():
        with sb_path.open("r", newline="", encoding="utf-8") as f:
            sb_rows = sum(1 for _ in csv.DictReader(f))

    status = {
        "daily": {
            "csv_count": len(csv_paths),
            "meta_count": len(meta_paths),
            "min_start_date": min((r["start_date"] for r in csv_ranges), default=None),
            "max_end_date": max((r["end_date"] for r in csv_ranges), default=None),
            "min_rows": min(row_counts),
            "max_rows": max(row_counts),
            "avg_rows": round(sum(row_counts) / len(row_counts), 2) if row_counts else 0,
        },
        "benchmarks": {
            "csv_count": len(bench_csvs),
            "files": [p.name for p in bench_csvs],
        },
        "manifest": {
            "total": len(manifest_records),
            "by_status": status_counts,
        },
        "failures": {
            "total": len(failure_records),
        },
        "stock_basic": {
            "exists": sb_path.exists(),
            "rows": sb_rows,
        },
    }

    if not quiet:
        print(json.dumps(status, ensure_ascii=False, indent=2))
    return status


def cmd_validate(data_dir: Optional[Path] = None, quiet: bool = False) -> dict:
    """
    校验 data/daily/ 下所有 CSV 的格式和内容完整性。
    检查项:
    - 表头是否正确 (date,open,high,low,close,volume)
    - 每行数据类型是否合法
    - 日期是否递增
    - 是否有空值或异常值
    """
    ddir = data_dir or DEFAULT_DATA_DIR
    if not ddir.exists():
        return {"valid": False, "error": f"目录不存在: {ddir}"}

    issues = []
    ok_count = 0
    total = 0

    for csv_path in sorted(ddir.glob("*.csv")):
        total += 1
        path_issues = []
        try:
            with csv_path.open("r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                hdr = reader.fieldnames
                if not hdr or set(hdr) != set(FIELD_NAMES):
                    path_issues.append(f"表头不匹配: {hdr}")

                dates_seen = set()
                prev_date = None
                row_count = 0
                for row in reader:
                    row_count += 1
                    d = row.get("date", "")
                    if not d:
                        path_issues.append(f"第 {row_count} 行缺少日期")
                        continue
                    # 日期格式
                    try:
                        date.fromisoformat(d)
                    except ValueError:
                        path_issues.append(f"第 {row_count} 行日期格式异常: {d}")
                    # 日期重复
                    if d in dates_seen:
                        path_issues.append(f"日期重复: {d}")
                    dates_seen.add(d)
                    # 日期乱序
                    if prev_date and d < prev_date:
                        path_issues.append(f"日期乱序: {prev_date} → {d}")
                    prev_date = d
                    # 数值字段
                    for col in ["open", "high", "low", "close", "volume"]:
                        try:
                            float(row.get(col, ""))
                        except (ValueError, TypeError):
                            path_issues.append(f"第 {row_count} 行 {col} 值异常: {row.get(col)}")

                if row_count == 0:
                    path_issues.append("空文件")
        except Exception as exc:
            path_issues.append(f"读取异常: {exc}")

        if path_issues:
            issues.append({"symbol": csv_path.stem, "issues": path_issues})
        else:
            ok_count += 1

    result = {
        "total_csvs": total,
        "valid": ok_count,
        "invalid": len(issues),
        "issues": issues[:50],  # 最多展示 50 个
    }
    if not quiet:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return result


# ---------------------------------------------------------------------------
# 内部辅助
# ---------------------------------------------------------------------------

def _get_symbol_list(source: str, limit: int, token: Optional[str] = None) -> List[str]:
    """获取股票代码列表。"""
    if source in ("tushare", "both"):
        try:
            stocks = fetch_stock_list_tushare(token)
            return [s["ts_code"] for s in stocks]
        except Exception:
            if source == "tushare":
                raise
    stocks = fetch_stock_list_akshare()
    return [s["symbol"] for s in stocks]


def _fetch_one_stock(
    source: str, symbol: str, start_date: str, end_date: str,
    adjust: str, token: Optional[str] = None,
) -> List[dict]:
    """抓取单只股票，source='both' 时优先 Tushare 回退 AkShare。"""
    if source == "tushare":
        return fetch_daily_tushare(symbol, start_date, end_date, adjust, token)
    if source == "akshare":
        return fetch_daily_akshare(symbol, start_date, end_date, adjust)

    # both: try tushare first, fallback to akshare
    tushare_err = None
    try:
        return fetch_daily_tushare(symbol, start_date, end_date, adjust, token)
    except Exception as exc:
        tushare_err = exc
    try:
        return fetch_daily_akshare(symbol, start_date, end_date, adjust)
    except Exception as exc:
        raise RuntimeError(
            f"Tushare: {tushare_err!r}; AkShare: {exc!r}"
        ) from exc


def _actual_source(fallback: str, symbol: str, token: Optional[str] = None) -> str:
    """判断 'both' 模式实际使用了哪个数据源。"""
    if fallback != "both":
        return fallback
    try:
        _get_tushare_pro(token)
        fetch_daily_tushare(symbol, "20240101", "20240105", "", token)
        return "tushare"
    except Exception:
        return "akshare"


def _write_stock_basic(path: Path, rows: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=METADATA_FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({
                k: row.get(k, "") for k in METADATA_FIELDS
            })


def _read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def _progress(current: int, total: int, status: str, detail: str) -> None:
    pct = current / total * 100 if total > 0 else 0
    print(f"[{current:4d}/{total}] {status}  {detail}", file=sys.stderr)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="独立 A 股日线数据抓取工具 — 按数据交付契约为量化策略框架准备数据",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s fetch-daily --source both --start-date 20210621 --end-date 20260621 --limit 500
  %(prog)s fetch-daily --source both --symbols 000001 600519 300750 --start-date 20210621 --end-date 20260621
  %(prog)s fetch-metadata --source both
  %(prog)s fetch-benchmarks --start-date 20180101 --end-date 20260621
  %(prog)s status
  %(prog)s retry-failures --source both
  %(prog)s validate
        """,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- fetch-daily ---
    fd = sub.add_parser("fetch-daily", help="抓取 A 股日线行情")
    fd.add_argument("--source", choices=["akshare", "tushare", "both"], default="both",
                    help="数据源 (default: both)")
    fd.add_argument("--output-dir", type=Path, default=DEFAULT_DATA_DIR,
                    help=f"输出目录 (default: {DEFAULT_DATA_DIR})")
    fd.add_argument("--start-date", default="20210621", help="起始日期 YYYYMMDD 或 YYYY-MM-DD")
    fd.add_argument("--end-date", default="20260621", help="结束日期 YYYYMMDD 或 YYYY-MM-DD")
    fd.add_argument("--adjust", choices=["", "qfq", "hfq"], default="",
                    help="复权方式: 空=不复权, qfq=前复权, hfq=后复权 (default: 不复权)")
    fd.add_argument("--limit", type=int, default=0,
                    help="最多抓取股票数，0=全部 (default: 0)")
    fd.add_argument("--symbols", nargs="*", help="指定股票代码列表")
    fd.add_argument("--sleep-seconds", type=float, default=0.5,
                    help="每次请求间隔秒数 (Tushare 建议 0.3+, AkShare 可更短)")
    fd.add_argument("--tushare-token", help="Tushare token (也可通过 .env 的 TUSHARE_TOKEN 设置)")
    fd.add_argument("--force", action="store_true", help="强制重新下载 (即使已有数据)")
    fd.add_argument("--min-rows", type=int, default=80, help="最少行数阈值 (default: 80)")
    fd.add_argument("--quiet", action="store_true", help="静默模式，只输出 JSON 结果")

    # --- fetch-metadata ---
    fm = sub.add_parser("fetch-metadata", help="抓取 A 股股票基础信息")
    fm.add_argument("--source", choices=["akshare", "tushare", "both"], default="both",
                    help="数据源 (default: both)")
    fm.add_argument("--output-path", type=Path, default=DEFAULT_STOCK_BASIC_PATH,
                    help=f"输出 CSV 路径 (default: {DEFAULT_STOCK_BASIC_PATH})")
    fm.add_argument("--tushare-token")
    fm.add_argument("--quiet", action="store_true")

    # --- fetch-benchmarks ---
    fb = sub.add_parser("fetch-benchmarks", help="下载基准指数日线数据")
    fb.add_argument("--output-dir", type=Path, default=DEFAULT_BENCHMARK_DIR,
                    help=f"输出目录 (default: {DEFAULT_BENCHMARK_DIR})")
    fb.add_argument("--start-date", default="20180101", help="起始日期 (default: 20180101)")
    fb.add_argument("--end-date", default="20260621", help="结束日期 (default: 20260621)")
    fb.add_argument("--ts-codes", nargs="*",
                    default=["000300.SH", "000905.SH", "000852.SH"],
                    help="基准指数 ts_code 列表 (default: 沪深300/中证500/中证1000)")
    fb.add_argument("--source", choices=["akshare", "tushare", "both"], default="both",
                    help="数据源 (default: both, Tushare 免费 index_daily 仅 5次/天)")
    fb.add_argument("--sleep-seconds", type=float, default=65.0,
                    help="请求间隔秒数 (Tushare index_daily 限制约 1次/分钟)")
    fb.add_argument("--tushare-token")
    fb.add_argument("--quiet", action="store_true")

    # --- retry-failures ---
    rf = sub.add_parser("retry-failures", help="重试之前失败的股票")
    rf.add_argument("--source", choices=["akshare", "tushare", "both"], default="both",
                    help="数据源 (default: both)")
    rf.add_argument("--output-dir", type=Path, default=DEFAULT_DATA_DIR)
    rf.add_argument("--start-date", default="20210621")
    rf.add_argument("--end-date", default="20260621")
    rf.add_argument("--adjust", choices=["", "qfq", "hfq"], default="")
    rf.add_argument("--sleep-seconds", type=float, default=0.5)
    rf.add_argument("--tushare-token")
    rf.add_argument("--min-rows", type=int, default=80)
    rf.add_argument("--quiet", action="store_true")

    # --- status ---
    ss = sub.add_parser("status", help="查看数据落库状态")
    ss.add_argument("--quiet", action="store_true")

    # --- validate ---
    sv = sub.add_parser("validate", help="校验已下载 CSV 的数据格式和完整性")
    sv.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    sv.add_argument("--quiet", action="store_true")

    return parser


def main():
    parser = _build_parser()
    args = parser.parse_args()
    token = getattr(args, "tushare_token", None) or _load_token()

    if args.command == "fetch-daily":
        limit = args.limit if args.limit and args.limit > 0 else 99999
        result = cmd_fetch_daily(
            source=args.source,
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            adjust=args.adjust,
            limit=limit,
            symbols=args.symbols,
            sleep_seconds=args.sleep_seconds,
            token=token,
            force=args.force,
            min_rows=args.min_rows,
            quiet=args.quiet,
        )
        if args.quiet:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.command == "fetch-metadata":
        result = cmd_fetch_metadata(
            source=args.source,
            output_path=args.output_path,
            token=token,
            quiet=args.quiet,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.command == "fetch-benchmarks":
        result = cmd_fetch_benchmarks(
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            ts_codes=args.ts_codes,
            source=args.source,
            sleep_seconds=args.sleep_seconds,
            token=token,
            quiet=args.quiet,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.command == "retry-failures":
        result = cmd_retry_failures(
            source=args.source,
            output_dir=args.output_dir,
            start_date=args.start_date,
            end_date=args.end_date,
            adjust=args.adjust,
            sleep_seconds=args.sleep_seconds,
            token=token,
            min_rows=args.min_rows,
            quiet=args.quiet,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

    elif args.command == "status":
        cmd_status(quiet=args.quiet)

    elif args.command == "validate":
        cmd_validate(data_dir=getattr(args, "data_dir", DEFAULT_DATA_DIR), quiet=args.quiet)


if __name__ == "__main__":
    main()
