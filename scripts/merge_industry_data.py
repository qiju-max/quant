#!/usr/bin/env python3
"""
合并行业分类数据：BaoStock + 申万 → 统一行业映射。

用法：
  .venv/bin/python scripts/merge_industry_data.py
"""

import csv
import json
import sys
from pathlib import Path
from typing import Dict

PROJECT = Path("/Users/jorben/Documents/Quant")


def main():
    industry_dir = PROJECT / "data" / "features" / "industry"

    # 1. Load BaoStock industry
    bs_map: Dict[str, dict] = {}
    bs_path = industry_dir / "baostock_industry.csv"
    if bs_path.exists():
        with bs_path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol", "").strip()
                if sym:
                    bs_map[sym] = {
                        "name_bs": row.get("name", ""),
                        "industry_bs": row.get("industry", ""),
                        "industry_class_bs": row.get("industry_classification", ""),
                    }
    print(f"BaoStock 行业: {len(bs_map)} 只")

    # 2. Load Shenwan industry
    sw_map: Dict[str, dict] = {}
    sw_path = industry_dir / "industry_map_sw.csv"
    if sw_path.exists():
        with sw_path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol", "").strip()
                if sym:
                    sw_map[sym] = {
                        "name_sw": row.get("name", ""),
                        "industry_l1_sw": row.get("industry_l1_sw", ""),
                        "industry_code_sw": row.get("industry_code_sw", ""),
                    }
    print(f"申万行业: {len(sw_map)} 只")

    # 3. Load core universe for reference
    core_symbols = set()
    core_path = PROJECT / "data" / "universe_core.csv"
    if core_path.exists():
        with core_path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol", "").strip()
                if sym:
                    core_symbols.add(sym)
    print(f"核心股票池: {len(core_symbols)} 只")

    # 4. Merge
    all_symbols = set()
    all_symbols.update(bs_map.keys())
    all_symbols.update(sw_map.keys())
    all_symbols.update(core_symbols)

    rows = []
    for sym in sorted(all_symbols):
        bs = bs_map.get(sym, {})
        sw = sw_map.get(sym, {})

        # Prefer Shenwan name, fallback to BaoStock
        name = sw.get("name_sw", "") or bs.get("name_bs", "")

        row = {
            "symbol": sym,
            "name": name,
            "industry_shenwan_l1": sw.get("industry_l1_sw", ""),
            "industry_shenwan_code": sw.get("industry_code_sw", ""),
            "industry_baostock": bs.get("industry_bs", ""),
            "industry_baostock_class": bs.get("industry_class_bs", ""),
            "in_core_universe": 1 if sym in core_symbols else 0,
        }
        rows.append(row)

    # 5. Write output
    output_path = industry_dir / "industry_map.csv"
    fields = [
        "symbol", "name",
        "industry_shenwan_l1", "industry_shenwan_code",
        "industry_baostock", "industry_baostock_class",
        "in_core_universe",
    ]

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    # Sidecar
    sidecar = {
        "source": "baostock_akshare_shenwan",
        "feature": "unified_industry_classification",
        "total_symbols": len(rows),
        "shenwan_mapped": len(sw_map),
        "baostock_mapped": len(bs_map),
        "core_universe": len(core_symbols),
        "sources": {
            "baostock": "CSRC industry classification",
            "shenwan": "Shenwan Level 1 industry (31 sectors)",
        },
    }
    sidecar_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    with sidecar_path.open("w", encoding="utf-8") as f:
        json.dump(sidecar, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 行业映射合并完成")
    print(f"   总计: {len(rows)} 只股票")
    print(f"   申万覆盖: {len(sw_map)} 只")
    print(f"   BaoStock覆盖: {len(bs_map)} 只")
    print(f"   核心池: {len(core_symbols)} 只")
    print(f"   输出: {output_path}")


if __name__ == "__main__":
    main()
