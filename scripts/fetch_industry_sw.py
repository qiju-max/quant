#!/usr/bin/env python3
"""
获取申万一级行业分类映射。

使用 AkShare 的 index_component_sw 获取每个申万一级行业的成分股。

输出：
  data/features/industry/industry_map_sw.csv
  字段: symbol, ts_code, name, industry_l1_sw, industry_code_sw, weight, inclusion_date, update_date
"""

import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict

PROJECT = Path("/Users/jorben/Documents/Quant")
sys.path.insert(0, str(PROJECT))


def import_akshare():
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
    elif plain.startswith(("0", "2", "3")):
        return f"{plain}.SZ"
    elif plain.startswith(("4", "8")):
        return f"{plain}.BJ"
    return text


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def main():
    ak = import_akshare()

    output_dir = PROJECT / "data" / "features" / "industry"
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = PROJECT / "data" / "fetch_manifest_industry.jsonl"

    print("📊 获取申万一级行业分类...", file=sys.stderr)

    # 1. Get Shenwan L1 industry list
    try:
        sw1_df = ak.sw_index_first_info()
        industries = []
        for _, row in sw1_df.iterrows():
            code = str(row.get("行业代码", "")).strip()
            name = str(row.get("行业名称", "")).strip()
            n_stocks = int(row.get("成份个数", 0))
            if code:
                industries.append({"code": code, "name": name, "n_stocks": n_stocks})

        print(f"   申万一级行业: {len(industries)} 个", file=sys.stderr)
    except Exception as e:
        print(f"❌ 获取行业列表失败: {e}", file=sys.stderr)
        return

    # 2. Get constituents for each industry
    symbol_map: Dict[str, dict] = {}  # symbol -> industry info
    success_count = 0
    fail_count = 0

    for ind in industries:
        code = ind["code"].replace(".SI", "")  # Remove .SI suffix
        name = ind["name"]
        try:
            df = ak.index_component_sw(symbol=code)
            for _, row in df.iterrows():
                stock_code = str(row.get("证券代码", "")).strip()
                stock_name = str(row.get("证券名称", "")).strip()
                weight = row.get("最新权重", "")
                inclusion_date = str(row.get("计入日期", ""))

                symbol = _plain_symbol(stock_code)
                if len(symbol) != 6:
                    continue

                symbol_map[symbol] = {
                    "symbol": symbol,
                    "ts_code": _ts_code(symbol),
                    "name": stock_name,
                    "industry_l1_sw": name,
                    "industry_code_sw": code,
                    "weight": weight,
                    "inclusion_date": inclusion_date,
                }

            success_count += 1
            print(f"   {name} ({code}): {len(df)} 只", file=sys.stderr)
        except Exception as e:
            fail_count += 1
            print(f"   ⚠️ {name} ({code}): {e}", file=sys.stderr)

        time.sleep(0.3)  # 礼貌间隔

    print(f"\n   成功: {success_count}/{len(industries)} 个行业", file=sys.stderr)
    print(f"   失败: {fail_count}/{len(industries)} 个行业", file=sys.stderr)
    print(f"   成分映射: {len(symbol_map)} 只股票", file=sys.stderr)

    # 3. Write output
    update_date = _timestamp()[:10]
    output_path = output_dir / "industry_map_sw.csv"

    rows = sorted(symbol_map.values(), key=lambda r: r["symbol"])
    fields = ["symbol", "ts_code", "name", "industry_l1_sw", "industry_code_sw",
              "weight", "inclusion_date", "update_date"]

    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            row["update_date"] = update_date
            writer.writerow(row)

    # 4. Write sidecar
    sidecar_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    sidecar = {
        "created_at": _timestamp(),
        "source": "akshare_shenwan_index_component_sw",
        "feature": "industry_classification_shenwan_l1",
        "total_symbols": len(rows),
        "industries_covered": success_count,
        "industries_total": len(industries),
        "fields": fields,
    }
    with sidecar_path.open("w", encoding="utf-8") as f:
        json.dump(sidecar, f, ensure_ascii=False, indent=2)

    # 5. Write manifest
    with manifest_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "created_at": _timestamp(),
            "status": "success",
            "feature": "industry_classification_shenwan_l1",
            "total_symbols": len(rows),
            "industries_covered": success_count,
            "industries_total": len(industries),
            "output_path": str(output_path),
        }, ensure_ascii=False) + "\n")

    print(f"\n✅ 申万行业分类完成", file=sys.stderr)
    print(f"   输出: {output_path}", file=sys.stderr)
    print(f"   股票数: {len(rows)}", file=sys.stderr)


if __name__ == "__main__":
    main()
