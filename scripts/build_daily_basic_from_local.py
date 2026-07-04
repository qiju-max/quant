#!/usr/bin/env python3
"""
从本地已有数据构建 daily_basic 字段（替代 Tushare daily_basic）。

Tushare free tier 限制 daily_basic 为 1次/小时，无法获取完整历史。
本脚本从已有的 BaoStock daily_ext + 财务数据计算 daily_basic 字段：

已有字段（直接复用）：
  turnover_rate  ← BaoStock turn
  pe_ttm         ← BaoStock peTTM
  pb             ← BaoStock pbMRQ
  ps_ttm         ← BaoStock psTTM

计算字段：
  total_mv       ← close × total_share
  circ_mv        ← close × float_share
  volume_ratio   ← volume / avg_volume_5d

需要从财务数据获取的字段（低频，随财报更新）：
  total_share    ← 财务 profit.totalShare（最新 pubDate <= trade_date）
  float_share    ← 财务 profit.liqaShare（最新 pubDate <= trade_date）

输出：
  data/features/daily_basic/{symbol}.csv
  字段: ts_code, trade_date, turnover_rate, pe_ttm, pb, ps_ttm,
        total_mv, circ_mv, volume_ratio, total_share, float_share, source
"""

import csv
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))


def _read_daily_ext(path: Path) -> Dict[str, dict]:
    """读取 BaoStock daily_ext，按日期索引。"""
    if not path.exists():
        return {}
    with path.open("r", newline="", encoding="utf-8") as f:
        return {row.get("date", ""): row for row in csv.DictReader(f) if row.get("date")}


def _read_qfq_price(path: Path) -> Dict[str, dict]:
    """读取 qfq 复权日线，按日期索引。"""
    if not path.exists():
        return {}
    with path.open("r", newline="", encoding="utf-8") as f:
        return {row.get("date", ""): row for row in csv.DictReader(f) if row.get("date")}


def _read_financial_shares(symbol: str, financial_dir: Path) -> List[dict]:
    """读取财务数据中的股本信息（point-in-time）。"""
    profit_path = financial_dir / "profit" / f"{symbol}.csv"
    if not profit_path.exists():
        return []
    rows = []
    with profit_path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pub_date = row.get("pubDate", "")
            total_share = row.get("totalShare", "")
            liqa_share = row.get("liqaShare", "")
            if pub_date and (total_share or liqa_share):
                rows.append({
                    "pubDate": pub_date,
                    "totalShare": total_share,
                    "liqaShare": liqa_share,
                })
    return sorted(rows, key=lambda r: r["pubDate"])


def _get_latest_shares(financial_rows: List[dict], trade_date: str) -> dict:
    """获取 trade_date 当天最新的股本数据（pubDate <= trade_date）。"""
    latest = {}
    for row in financial_rows:
        if row["pubDate"] <= trade_date:
            latest = row
        else:
            break
    return latest


def _calc_volume_ratio(symbol: str, date: str, volume: float,
                       qfq_rows: Dict[str, dict], window: int = 5) -> float:
    """计算量比 = volume / 过去N日平均成交量。"""
    dates = sorted(qfq_rows.keys())
    try:
        idx = dates.index(date)
    except ValueError:
        return 0.0

    start_idx = max(0, idx - window)
    if start_idx == idx:
        return 1.0

    avg_vol = 0.0
    count = 0
    for i in range(start_idx, idx):
        v = qfq_rows.get(dates[i], {}).get("volume", "")
        if v not in ("", None):
            try:
                avg_vol += float(v)
                count += 1
            except (ValueError, TypeError):
                pass

    if count == 0 or avg_vol == 0:
        return 1.0

    return round(volume / (avg_vol / count), 4)


def build_one_stock(symbol: str,
                    ext_dir: Path,
                    qfq_dir: Path,
                    financial_dir: Path,
                    output_dir: Path) -> Optional[dict]:
    """为单只股票构建 daily_basic 数据。"""
    ext_path = ext_dir / f"{symbol}.csv"
    qfq_path = qfq_dir / f"{symbol}.csv"
    output_path = output_dir / f"{symbol}.csv"

    ext_rows = _read_daily_ext(ext_path)
    if not ext_rows:
        return None

    qfq_rows = _read_qfq_price(qfq_path)
    financial_shares = _read_financial_shares(symbol, financial_dir)

    fields = [
        "ts_code", "trade_date",
        "turnover_rate", "pe_ttm", "pb", "ps_ttm",
        "total_mv", "circ_mv", "volume_ratio",
        "total_share", "float_share",
        "source",
    ]

    rows = []
    for date in sorted(ext_rows.keys()):
        ext = ext_rows[date]
        qfq = qfq_rows.get(date, {})
        shares = _get_latest_shares(financial_shares, date)

        close_val = qfq.get("close", "") or ext.get("close", "")
        volume_val = ext.get("volume", "")

        # 计算市值
        total_share = shares.get("totalShare", "")
        float_share = shares.get("liqaShare", "")

        total_mv = ""
        circ_mv = ""
        try:
            if close_val and total_share:
                total_mv = round(float(close_val) * float(total_share), 2)
            if close_val and float_share:
                circ_mv = round(float(close_val) * float(float_share), 2)
        except (ValueError, TypeError):
            pass

        # 量比
        vol_ratio = 1.0
        try:
            vol = float(volume_val) if volume_val not in ("", None) else 0.0
            vol_ratio = _calc_volume_ratio(symbol, date, vol, qfq_rows)
        except (ValueError, TypeError):
            pass

        row = {
            "ts_code": ext.get("code", f"{symbol}.SZ"),
            "trade_date": date,
            "turnover_rate": ext.get("turn", ""),
            "pe_ttm": ext.get("peTTM", ""),
            "pb": ext.get("pbMRQ", ""),
            "ps_ttm": ext.get("psTTM", ""),
            "total_mv": total_mv,
            "circ_mv": circ_mv,
            "volume_ratio": vol_ratio,
            "total_share": total_share,
            "float_share": float_share,
            "source": "local_calculated",
        }
        rows.append(row)

    # 写入
    output_dir.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    # Sidecar
    meta = {
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "symbol": symbol,
        "source": "local_calculated",
        "feature": "daily_basic_calculated",
        "rows": len(rows),
        "start_date": rows[0]["trade_date"] if rows else "",
        "end_date": rows[-1]["trade_date"] if rows else "",
        "notes": "Calculated from BaoStock daily_ext + qfq prices + financial shares. "
                 "Tushare daily_basic unavailable on free tier (1 call/hour limit).",
    }
    sidecar_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    with sidecar_path.open("w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    return {"symbol": symbol, "rows": len(rows), "path": str(output_path)}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Build daily_basic from local data")
    parser.add_argument("--limit", type=int, default=0, help="Limit stocks")
    parser.add_argument("--symbols", nargs="*", help="Specific symbols")
    args = parser.parse_args()

    ext_dir = PROJECT / "data" / "features" / "baostock_daily_ext"
    qfq_dir = PROJECT / "data" / "adjusted" / "daily_qfq"
    financial_dir = PROJECT / "data" / "features" / "financial"
    output_dir = PROJECT / "data" / "features" / "daily_basic"

    # Get target symbols
    if args.symbols:
        symbols = args.symbols
    else:
        symbols = sorted([p.stem for p in ext_dir.glob("*.csv")])

    if args.limit and args.limit > 0:
        symbols = symbols[:args.limit]

    print(f"📊 构建 daily_basic (本地计算)")
    print(f"   数据源: BaoStock daily_ext + qfq + financial shares")
    print(f"   目标: {len(symbols)} 只股票")
    print(f"   输出: {output_dir}")
    print()

    t0 = time.time()
    succeeded = 0
    failed = 0

    manifest_path = PROJECT / "data" / "fetch_manifest_daily_basic.jsonl"

    for i, sym in enumerate(symbols):
        try:
            result = build_one_stock(sym, ext_dir, qfq_dir, financial_dir, output_dir)
            if result:
                succeeded += 1
                if (i + 1) % 50 == 0:
                    print(f"  [{i+1:4d}/{len(symbols)}] {sym}: {result['rows']} 行", file=sys.stderr)
        except Exception as e:
            failed += 1
            print(f"  ❌ {sym}: {e}", file=sys.stderr)

    # Write manifest
    with manifest_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "status": "batch_complete",
            "feature": "daily_basic_calculated",
            "source": "local_calculated",
            "symbols_processed": succeeded,
            "symbols_failed": failed,
            "notes": "Calculated from BaoStock daily_ext + qfq + financial shares. "
                     "Tushare free tier too limited (1 call/hr) for historical data.",
        }, ensure_ascii=False) + "\n")

    elapsed = time.time() - t0
    print(f"\n✅ daily_basic 本地计算完成 ({elapsed:.0f}s)")
    print(f"   成功: {succeeded}")
    print(f"   失败: {failed}")
    print(f"   输出: {output_dir}")


if __name__ == "__main__":
    main()
