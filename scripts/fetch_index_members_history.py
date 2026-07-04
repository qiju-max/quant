#!/usr/bin/env python3
"""
获取指数历史成分股（沪深300/中证500/中证1000/上证50）。

数据源：
- AkShare index_stock_cons (东方财富)：当前成分 + 纳入日期
- 由于免费 Tushare 不支持 index_member，历史成分只能通过"纳入日期"反推

输出结构：
  data/features/index_members/history/{index_code}.csv
  字段: index_code, trade_date, symbol, name, weight, source, adjustment_type

限制说明（写入 manifest）：
- 本数据为"基于当前成分+纳入日期的近似历史"，非真实历史调仓记录
- 无法获知已调出成分的退出日期，因此近似度随时间前推而降低
- CSI 指数通常每半年调仓（6月/12月），两次调仓之间成分不变
"""

import csv
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Dict, List, Optional

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))


def import_akshare():
    import os
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        os.environ.pop(key, None)
    import akshare as ak
    return ak


def _plain_symbol(symbol: str) -> str:
    text = str(symbol).strip()
    if "." in text:
        return text.split(".", 1)[0]
    if text.lower().startswith(("sh", "sz", "bj")):
        return text[2:]
    return text


def _ts_code(symbol: str) -> str:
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


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


INDEX_CONFIGS = {
    "000300": {
        "name": "沪深300",
        "ts_code": "000300.SH",
        "source_func": "index_stock_cons",
        "description": "CSI 300 Index - current constituents with inclusion dates from EastMoney",
    },
    "000905": {
        "name": "中证500",
        "ts_code": "000905.SH",
        "source_func": "index_stock_cons",
        "description": "CSI 500 Index",
    },
    "000852": {
        "name": "中证1000",
        "ts_code": "000852.SH",
        "source_func": "index_stock_cons",
        "description": "CSI 1000 Index",
    },
    "000016": {
        "name": "上证50",
        "ts_code": "000016.SH",
        "source_func": "index_stock_cons",
        "description": "SSE 50 Index",
    },
}


def fetch_index_cons_eastmoney(ak, index_code: str) -> List[dict]:
    """通过东方财富获取指数成分股及纳入日期。"""
    try:
        df = ak.index_stock_cons(symbol=index_code)
    except Exception as e:
        print(f"  ❌ index_stock_cons({index_code}) failed: {e}", file=sys.stderr)
        return []

    rows = []
    for _, row in df.iterrows():
        stock_code = str(row.get("品种代码", "")).strip()
        stock_name = str(row.get("品种名称", "")).strip()
        inclusion_date = str(row.get("纳入日期", "")).strip()
        symbol = _plain_symbol(stock_code)
        if len(symbol) != 6:
            continue
        rows.append({
            "index_code": index_code,
            "symbol": symbol,
            "ts_code": _ts_code(symbol),
            "name": stock_name,
            "inclusion_date": inclusion_date,
            "source": "eastmoney_akshare",
        })
    return rows


def fetch_index_weight_csindex(ak, index_code: str) -> Dict[str, float]:
    """通过中证指数获取当前权重。"""
    try:
        df = ak.index_stock_cons_weight_csindex(symbol=index_code)
    except Exception:
        return {}
    weights = {}
    for _, row in df.iterrows():
        code = str(row.get("成分券代码", ""))
        w = row.get("权重", 0)
        symbol = _plain_symbol(code)
        if symbol:
            weights[symbol] = float(w) if w else 0.0
    return weights


def generate_historical_snapshots(
    constituents: List[dict],
    index_code: str,
    start_date: str = "2021-06-21",
    end_date: str = "2026-06-18",
) -> List[dict]:
    """
    基于当前成分+纳入日期，生成月度调整日的历史成分快照。

    CSI 指数每半年调仓（通常6月和12月的第二个星期五后的下一个交易日）。
    我们取每月最后一个交易日作为快照日期。

    逻辑：
    - 对于每个快照日期，成分股 = {stock | stock.inclusion_date <= snapshot_date}
    - 这无法捕捉已调出的股票，因此是近似值
    """
    # 生成每月快照日期（月末）
    snapshots = []
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)

    # 收集所有已知的纳入日期
    inclusion_map: Dict[str, str] = {}  # symbol -> inclusion_date
    name_map: Dict[str, str] = {}
    for c in constituents:
        sym = c["symbol"]
        inc_date = c.get("inclusion_date", "")
        if inc_date and inc_date <= end_date:
            inclusion_map[sym] = inc_date
        name_map[sym] = c.get("name", "")

    # 生成月度快照
    current = start
    snapshot_rows = []

    # 对于每个月的最后一个交易日近似（用月末日期）
    current_year = start.year
    current_month = start.month
    end_year = end.year
    end_month = end.month

    while (current_year, current_month) <= (end_year, end_month):
        # 使用月末日期近似
        if current_month == 12:
            snapshot_date = date(current_year, 12, 31)
        else:
            snapshot_date = date(current_year, current_month + 1, 1) - timedelta(days=1)

        # 确保不超过end_date
        if snapshot_date > end:
            snapshot_date = end

        snapshot_date_str = snapshot_date.isoformat()

        # 筛选该日期前的成分
        for c in constituents:
            inc_date = c.get("inclusion_date", "")
            if inc_date and inc_date <= snapshot_date_str and inc_date >= "2021-01-01":
                snapshot_rows.append({
                    "index_code": index_code,
                    "effective_date": snapshot_date_str,
                    "symbol": c["symbol"],
                    "name": c.get("name", ""),
                    "inclusion_date": inc_date,
                    "source": "eastmoney_akshare_approx",
                })

        # 移动到下个月
        if current_month == 12:
            current_year += 1
            current_month = 1
        else:
            current_month += 1

    return snapshot_rows


def main():
    output_dir = PROJECT / "data" / "features" / "index_members" / "history"
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = PROJECT / "data" / "fetch_manifest_index_members_history.jsonl"
    failures_path = PROJECT / "data" / "fetch_failures_index_members_history.jsonl"

    ak = import_akshare()

    all_results = {}
    all_failures = []

    for index_code, config in INDEX_CONFIGS.items():
        print(f"\n📊 处理 {config['name']} ({index_code})...", file=sys.stderr)

        started_at = _timestamp()

        # 1. 获取当前成分 + 纳入日期
        constituents = fetch_index_cons_eastmoney(ak, index_code)
        if not constituents:
            all_failures.append({
                "created_at": started_at,
                "index_code": index_code,
                "status": "failed",
                "error": "No constituents returned",
            })
            continue

        print(f"   当前成分数: {len(constituents)}", file=sys.stderr)

        # 2. 尝试获取权重
        weights = fetch_index_weight_csindex(ak, index_code)
        if weights:
            for c in constituents:
                if c["symbol"] in weights:
                    c["weight"] = weights[c["symbol"]]
            print(f"   权重数据: {len(weights)} 只", file=sys.stderr)

        # 3. 生成历史快照
        print(f"   生成月度历史快照...", file=sys.stderr)
        snapshot_rows = generate_historical_snapshots(constituents, index_code)

        # 4. 按日期排序去重
        snapshot_rows.sort(key=lambda r: (r["effective_date"], r["symbol"]))

        # 5. 写入历史成分文件
        output_path = output_dir / f"{index_code}.csv"
        if snapshot_rows:
            fields = ["index_code", "effective_date", "symbol", "name", "inclusion_date", "source"]
            with output_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(snapshot_rows)

        # 6. 写入当前成分文件（用于对照）
        current_output_path = output_dir / f"{index_code}_current.csv"
        if constituents:
            cfields = ["index_code", "symbol", "ts_code", "name", "inclusion_date", "weight", "source"]
            with current_output_path.open("w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=cfields, extrasaction="ignore")
                writer.writeheader()
                for c in constituents:
                    c["index_code"] = index_code
                    writer.writerow(c)

        # 7. 写 sidecar
        sidecar = {
            "created_at": started_at,
            "source": "akshare_eastmoney_csindex",
            "feature": "index_members_history",
            "index_code": index_code,
            "index_name": config["name"],
            "current_constituents": len(constituents),
            "snapshot_rows": len(snapshot_rows),
            "frequency": "monthly_approximate",
            "limitations": [
                "基于当前成分+纳入日期反推，非真实历史调仓记录",
                "已调出成分无法获知退出日期，时间越早近似度越低",
                "CSI指数通常每半年调仓(6月/12月)，两次调仓之间成分不变",
                "月度快照为月末日期近似，非实际交易日",
            ],
        }
        sidecar_path = output_path.with_suffix(output_path.suffix + ".meta.json")
        with sidecar_path.open("w", encoding="utf-8") as f:
            json.dump(sidecar, f, ensure_ascii=False, indent=2)

        # 8. 写 manifest
        with manifest_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({
                "created_at": started_at,
                "status": "success",
                "index_code": index_code,
                "index_name": config["name"],
                "current_constituents": len(constituents),
                "snapshot_rows": len(snapshot_rows),
                "source": "akshare_eastmoney_csindex",
                "frequency": "monthly_approximate",
                "output_path": str(output_path),
                "limitations": sidecar["limitations"],
            }, ensure_ascii=False) + "\n")

        all_results[index_code] = {
            "current_constituents": len(constituents),
            "snapshot_rows": len(snapshot_rows),
            "output_path": str(output_path),
        }

        print(f"   ✅ 快照行数: {len(snapshot_rows)}, 文件: {output_path}", file=sys.stderr)

        time.sleep(1.0)  # 礼貌间隔

    # 汇总
    print(f"\n{'='*60}", file=sys.stderr)
    print(f"📊 指数成分历史获取完成", file=sys.stderr)
    for idx, result in all_results.items():
        print(f"   {idx}: {result['current_constituents']} 只当前成分, "
              f"{result['snapshot_rows']} 条快照记录", file=sys.stderr)

    if all_failures:
        print(f"\n❌ 失败: {len(all_failures)}", file=sys.stderr)
        with failures_path.open("a", encoding="utf-8") as f:
            for failure in all_failures:
                f.write(json.dumps(failure, ensure_ascii=False) + "\n")

    return {"results": all_results, "failures": all_failures}


if __name__ == "__main__":
    main()
