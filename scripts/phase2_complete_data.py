#!/usr/bin/env python3
"""
Phase 2: 财务数据扩展完成后，完成剩余步骤。

步骤:
1. 扩展 BaoStock 数据覆盖 (从 universe.csv 中的更多股票)
2. 重新构建 daily_basic (使用完整财务数据)
3. 重新构建 enriched 数据 (包含新的指数成分、财务数据)

前置条件: 财务数据扩展已完成 (data/fetch_manifest_baostock_financials.jsonl 中所有302只股票已处理)

用法:
  .venv/bin/python scripts/phase2_complete_data.py [--limit-n-stocks N]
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
    symbols = []
    with universe_path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row.get("symbol", "").strip()
            if sym and len(sym) == 6:
                symbols.append(sym)
    return symbols


def get_existing_symbols(data_dir: Path) -> Set[str]:
    return {p.stem for p in data_dir.glob("*.csv")}


def check_financials_complete() -> bool:
    """检查财务数据是否对核心股票池完成扩展。"""
    import json
    financial_dir = PROJECT / "data" / "features" / "financial" / "profit"
    core_path = PROJECT / "data" / "universe_core.csv"

    core_symbols = set()
    with core_path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row.get("symbol", "").strip()
            if sym:
                core_symbols.add(sym)

    complete = 0
    insufficient = 0
    for sym in core_symbols:
        fpath = financial_dir / f"{sym}.csv"
        if fpath.exists():
            with fpath.open("r") as fp:
                rows = sum(1 for _ in fp) - 1  # minus header
            if rows >= 15:  # at least 15 quarters of data
                complete += 1
            else:
                insufficient += 1
        else:
            insufficient += 1

    print(f"财务数据检查: {complete}/{len(core_symbols)} 完成 (>=15行), {insufficient} 不足")
    return insufficient == 0


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Phase 2: Complete data after financials")
    parser.add_argument("--limit-n-stocks", type=int, default=0,
                        help="Limit new stocks to fetch (0=all)")
    parser.add_argument("--skip-financials-check", action="store_true",
                        help="Skip the financials completion check")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show what would be done without doing it")
    args = parser.parse_args()

    # Check prerequisites
    if not args.skip_financials_check and not args.dry_run:
        if not check_financials_complete():
            print("\n⚠️ 财务数据扩展尚未完成。请等待后台任务完成后再运行。")
            print("   检查: tail -5 data/fetch_manifest_baostock_financials.jsonl")
            return

    start_date = "20210621"
    end_date = "20260618"
    years = list(range(2021, 2027))
    quarters = [1, 2, 3, 4]

    # 1. Extend Baostock coverage for more stocks
    qfq_dir = PROJECT / "data" / "adjusted" / "daily_qfq"
    ext_dir = PROJECT / "data" / "features" / "baostock_daily_ext"
    existing = get_existing_symbols(qfq_dir)

    universe_path = PROJECT / "data" / "universe.csv"
    all_symbols = get_universe_symbols(universe_path)
    missing = [s for s in all_symbols if s not in existing]

    print(f"\n📊 股票池扩展状态")
    print(f"   universe.csv: {len(all_symbols)} 只")
    print(f"   已有 qfq: {len(existing)} 只")
    print(f"   待补充: {len(missing)} 只")

    if args.limit_n_stocks and args.limit_n_stocks > 0:
        missing = missing[:args.limit_n_stocks]
        print(f"   本次限制: {len(missing)} 只")

    if args.dry_run:
        print("\n⚠️ Dry run — 不会实际执行")
        return

    t0 = time.time()

    if missing:
        # 1a. Fetch qfq for new stocks
        print(f"\n{'='*60}")
        print(f"步骤 1/5: qfq 日线 ({len(missing)} 只)")
        result = fetch_baostock_adjusted_daily(
            output_dir=qfq_dir,
            start_date=start_date,
            end_date=end_date,
            symbols=missing,
            adjust="qfq",
            sleep_seconds=0.03,
            force=False,
        )
        print(f"   成功: {result.succeeded}, 跳过: {result.skipped}, 失败: {result.failed}")

        # 1b. Fetch daily_ext for new stocks
        print(f"\n{'='*60}")
        print(f"步骤 2/5: daily_ext ({len(missing)} 只)")
        result = fetch_baostock_daily_ext(
            output_dir=ext_dir,
            start_date=start_date,
            end_date=end_date,
            symbols=missing,
            sleep_seconds=0.03,
            force=False,
        )
        print(f"   成功: {result.succeeded}, 跳过: {result.skipped}, 失败: {result.failed}")

        # 1c. Fetch financials for new stocks
        print(f"\n{'='*60}")
        print(f"步骤 3/5: 财务数据 ({len(missing)} 只)")
        financial_dir = PROJECT / "data" / "features" / "financial"
        result = fetch_baostock_financials(
            output_dir=financial_dir,
            years=years,
            quarters=quarters,
            symbols=missing,
            sleep_seconds=0.02,
            force=False,
        )
        print(f"   成功: {result.get('succeeded', 0)}, 失败: {result.get('failed', 0)}")

    # 2. Rebuild limits
    print(f"\n{'='*60}")
    print(f"步骤 4/5: 涨跌停限制")
    limits_dir = PROJECT / "data" / "features" / "limits" / "calculated"
    stock_basic_path = PROJECT / "data" / "stock_basic.csv"
    result = generate_calculated_limits(
        daily_ext_dir=ext_dir,
        stock_basic_path=stock_basic_path,
        output_dir=limits_dir,
    )
    print(f"   成功: {result.get('succeeded', 0)}, 失败: {result.get('failed', 0)}")

    # 3. Rebuild daily_basic from local
    print(f"\n{'='*60}")
    print(f"步骤 5/5: daily_basic 本地计算")
    import subprocess
    subprocess.run([
        str(PROJECT / ".venv/bin/python"),
        str(PROJECT / "scripts/build_daily_basic_from_local.py"),
    ], cwd=str(PROJECT))

    # 4. Rebuild enriched data
    print(f"\n{'='*60}")
    print(f"步骤 6/5: 重建 enriched 数据")
    enriched_dir = PROJECT / "data" / "enriched" / "daily_qfq_ext"
    index_members_dir = PROJECT / "data" / "features" / "index_members"
    result = build_enriched_daily_data(
        price_dir=qfq_dir,
        daily_ext_dir=ext_dir,
        limits_dir=limits_dir,
        output_dir=enriched_dir,
        index_members_dir=index_members_dir,
        financial_dir=financial_dir,
    )
    print(f"   成功: {result.get('succeeded', 0)}, 失败: {result.get('failed', 0)}")

    elapsed = time.time() - t0
    new_total = len(get_existing_symbols(qfq_dir))

    print(f"\n{'='*60}")
    print(f"✅ Phase 2 完成 ({elapsed:.0f}s)")
    print(f"   qfq 总计: {new_total} 只")
    print(f"   enriched 总计: {result.get('succeeded', 0)} 只")
    print(f"   下一步: 重新构建 universe")
    print(f"     .venv/bin/python -m quant_agent.cli build-universe "
          f"--data-dir data/adjusted/daily_qfq --output-path data/universe_expanded.csv")


if __name__ == "__main__":
    main()
