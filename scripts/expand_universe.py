#!/usr/bin/env python3
"""
扩大股票池：放宽过滤条件，构建更广泛的股票池。

当前 core universe: 302 只股票（min 1150 个交易日, high volume threshold）
扩大目标: 增加股票数同时保持质量

用法：
  .venv/bin/python scripts/expand_universe.py [--name universe_wide]
"""

import csv
import json
import sys
from pathlib import Path

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))

from quant_agent.universe import build_universe


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Build expanded stock universe")
    parser.add_argument("--name", default="universe_wide",
                        help="输出文件名前缀 (default: universe_wide)")
    parser.add_argument("--min-trading-days", type=int, default=500,
                        help="最少交易日数 (default: 500, core 用的是 1150)")
    parser.add_argument("--min-daily-volume", type=float, default=50000,
                        help="最低日均成交量 (default: 50000, core 用的是 200000)")
    parser.add_argument("--min-list-days", type=int, default=250,
                        help="最少上市天数 (default: 250)")
    parser.add_argument("--max-stale-days", type=int, default=60,
                        help="最大过期天数，超过此天数未交易则排除 (default: 60)")
    parser.add_argument("--as-of-date", default="2026-06-22",
                        help="截止日期 (default: 2026-06-22)")
    parser.add_argument("--exclude-st", action="store_true", default=True,
                        help="排除 ST 股票 (default: True)")
    parser.add_argument("--exclude-bj", action="store_true", default=True,
                        help="排除北交所 (default: True)")
    args = parser.parse_args()

    data_dir = PROJECT / "data" / "adjusted" / "daily_qfq"
    daily_ext_dir = PROJECT / "data" / "features" / "baostock_daily_ext"
    metadata_path = PROJECT / "data" / "stock_basic.csv"
    output_path = PROJECT / "data" / f"{args.name}.csv"

    print(f"📊 构建扩展股票池")
    print(f"   数据源: {data_dir}")
    print(f"   交易日最少: {args.min_trading_days}")
    print(f"   日均成交量最低: {args.min_daily_volume}")
    print(f"   上市天数最少: {args.min_list_days}")
    print(f"   截止日期: {args.as_of_date}")
    print()

    result = build_universe(
        data_dir=data_dir,
        output_path=output_path,
        metadata_path=metadata_path,
        min_trading_days=args.min_trading_days,
        min_daily_volume=args.min_daily_volume,
        min_list_days=args.min_list_days,
        max_stale_days=args.max_stale_days,
        as_of_date=args.as_of_date,
        exclude_st=args.exclude_st,
        exclude_bj=args.exclude_bj,
    )

    print(f"\n{'='*60}")
    print(f"✅ 股票池构建完成")
    print(f"   入选: {result.get('accepted', 0)} 只")
    print(f"   拒绝: {result.get('rejected', 0)} 只")
    print(f"   输出: {output_path}")

    # 保存构建参数
    meta_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    meta = {
        "created_at": result.get("created_at", ""),
        "source": "expand_universe_script",
        "parameters": {
            "min_trading_days": args.min_trading_days,
            "min_daily_volume": args.min_daily_volume,
            "min_list_days": args.min_list_days,
            "max_stale_days": args.max_stale_days,
            "as_of_date": args.as_of_date,
            "exclude_st": args.exclude_st,
            "exclude_bj": args.exclude_bj,
        },
        "result": {
            "accepted": result.get("accepted", 0),
            "rejected": result.get("rejected", 0),
        },
    }
    with meta_path.open("w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
