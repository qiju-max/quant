#!/usr/bin/env python3
"""
扩展 BaoStock 数据覆盖：为 universe.csv 中尚未覆盖的股票拉取数据。

当前状态:
- data/adjusted/daily_qfq: 302 只 (core universe)
- data/universe.csv: 1515 只 (更广泛的选股池)
- 差距: ~1213 只股票需要补充 BaoStock 数据

执行步骤:
1. 为缺失的股票拉取 qfq 日线
2. 为缺失的股票拉取 daily_ext (估值、换手率、ST等)
3. 为缺失的股票生成涨跌停限制
4. 为缺失的股票拉取财务数据
5. 重新构建 enriched 数据

用法:
  .venv/bin/python scripts/extend_baostock_coverage.py [--limit N]
"""

import csv
import json
import sys
import time
from pathlib import Path
from typing import List, Set

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))

from quant_agent.data_sources import (
    fetch_baostock_adjusted_daily,
    fetch_baostock_daily_ext,
    fetch_baostock_financials,
    generate_calculated_limits,
    build_enriched_daily_data,
)


def get_universe_symbols(universe_path: Path) -> List[str]:
    """从 universe CSV 获取股票代码列表。"""
    symbols = []
    with universe_path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row.get("symbol", "").strip()
            if sym and len(sym) == 6:
                symbols.append(sym)
    return symbols


def get_existing_symbols(data_dir: Path) -> Set[str]:
    """获取已有数据的股票代码集合。"""
    return {p.stem for p in data_dir.glob("*.csv")}


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Extend BaoStock data coverage")
    parser.add_argument("--limit", type=int, default=0,
                        help="Limit number of new stocks to fetch (0=all)")
    parser.add_argument("--skip-financials", action="store_true",
                        help="Skip financial data fetch")
    parser.add_argument("--skip-enriched", action="store_true",
                        help="Skip enriched data rebuild")
    args = parser.parse_args()

    start_date = "20210621"
    end_date = "20260618"
    years = list(range(2021, 2027))
    quarters = [1, 2, 3, 4]

    # 1. 确定需要补充的股票
    universe_path = PROJECT / "data" / "universe.csv"
    all_symbols = get_universe_symbols(universe_path)
    print(f"📊 universe.csv: {len(all_symbols)} 只股票")

    qfq_dir = PROJECT / "data" / "adjusted" / "daily_qfq"
    ext_dir = PROJECT / "data" / "features" / "baostock_daily_ext"
    existing = get_existing_symbols(qfq_dir)
    print(f"   已有 qfq: {len(existing)} 只")

    missing = [s for s in all_symbols if s not in existing]
    print(f"   待补充: {len(missing)} 只")

    if args.limit and args.limit > 0:
        missing = missing[:args.limit]
        print(f"   本次限制: {len(missing)} 只")

    if not missing:
        print("✅ 所有股票已覆盖")
        return

    t0 = time.time()

    # 2. 拉取 qfq 日线 (后复权)
    print(f"\n{'='*60}")
    print(f"📈 步骤 1/4: 拉取 qfq 日线 ({len(missing)} 只)")
    result_qfq = fetch_baostock_adjusted_daily(
        output_dir=qfq_dir,
        start_date=start_date,
        end_date=end_date,
        symbols=missing,
        adjust="qfq",
        sleep_seconds=0.03,
        force=False,
    )
    print(f"   成功: {result_qfq.succeeded}, 跳过: {result_qfq.skipped}, 失败: {result_qfq.failed}")

    # 3. 拉取 daily_ext (估值、换手率、ST等)
    print(f"\n{'='*60}")
    print(f"📈 步骤 2/4: 拉取 daily_ext ({len(missing)} 只)")
    result_ext = fetch_baostock_daily_ext(
        output_dir=ext_dir,
        start_date=start_date,
        end_date=end_date,
        symbols=missing,
        sleep_seconds=0.03,
        force=False,
    )
    print(f"   成功: {result_ext.succeeded}, 跳过: {result_ext.skipped}, 失败: {result_ext.failed}")

    # 4. 生成涨跌停限制
    print(f"\n{'='*60}")
    print(f"📈 步骤 3/4: 生成涨跌停限制")
    limits_dir = PROJECT / "data" / "features" / "limits" / "calculated"
    stock_basic_path = PROJECT / "data" / "stock_basic.csv"
    result_limits = generate_calculated_limits(
        daily_ext_dir=ext_dir,
        stock_basic_path=stock_basic_path,
        output_dir=limits_dir,
        universe_path=universe_path,
    )
    print(f"   处理: {result_limits.get('requested', 0)}, "
          f"成功: {result_limits.get('succeeded', 0)}, "
          f"失败: {result_limits.get('failed', 0)}")

    # 5. 拉取财务数据 (可选)
    if not args.skip_financials:
        print(f"\n{'='*60}")
        print(f"📈 步骤 4a/4: 拉取财务数据")
        financial_dir = PROJECT / "data" / "features" / "financial"
        result_fin = fetch_baostock_financials(
            output_dir=financial_dir,
            years=years,
            quarters=quarters,
            symbols=missing,
            sleep_seconds=0.02,
            force=False,
        )
        print(f"   请求: {result_fin.get('requested', 0)}, "
              f"成功: {result_fin.get('succeeded', 0)}, "
              f"跳过: {result_fin.get('skipped', 0)}, "
              f"失败: {result_fin.get('failed', 0)}")

    # 6. 重新构建 enriched 数据
    if not args.skip_enriched:
        print(f"\n{'='*60}")
        print(f"📈 步骤 5/4: 重新构建 enriched 数据")
        enriched_dir = PROJECT / "data" / "enriched" / "daily_qfq_ext"
        index_members_dir = PROJECT / "data" / "features" / "index_members"
        financial_dir = PROJECT / "data" / "features" / "financial"
        result_enriched = build_enriched_daily_data(
            price_dir=qfq_dir,
            daily_ext_dir=ext_dir,
            limits_dir=limits_dir,
            output_dir=enriched_dir,
            universe_path=universe_path,
            index_members_dir=index_members_dir,
            financial_dir=financial_dir,
        )
        print(f"   处理: {result_enriched.get('requested', 0)}, "
              f"成功: {result_enriched.get('succeeded', 0)}, "
              f"失败: {result_enriched.get('failed', 0)}")

    elapsed = time.time() - t0

    print(f"\n{'='*60}")
    print(f"✅ 数据扩展完成 ({elapsed:.0f}s)")
    print(f"   qfq 新增: {result_qfq.succeeded} 只")
    print(f"   daily_ext 新增: {result_ext.succeeded} 只")

    # 更新 universe
    new_total = len(get_existing_symbols(qfq_dir))
    print(f"   qfq 总计: {new_total} 只")


if __name__ == "__main__":
    main()
