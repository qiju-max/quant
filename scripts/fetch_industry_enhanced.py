#!/usr/bin/env python3
"""
增强行业分类数据：补充申万一级/二级行业分类。

当前仅有 BaoStock 行业分类（CSRC 标准）。
目标：补充申万行业分类（Shenwan），这是 A 股量化研究中最常用的行业分类标准。

数据源：
- AkShare: stock_board_industry_name_em (申万行业分类)
- 申万一级/二级行业映射

输出：
  data/features/industry/industry_map.csv
  字段: symbol, ts_code, name, industry_source, industry_l1, industry_l2, update_date
"""

import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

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


def fetch_sw_industry_map(ak) -> Dict[str, dict]:
    """
    获取申万行业分类。

    方法：遍历所有申万行业板块，获取每个板块的成分股。
    这会给出 申万一级行业 → 成分股 的映射。
    """
    sw_map: Dict[str, dict] = {}  # symbol -> {industry_l1, ...}

    try:
        # 获取所有申万行业板块列表
        # sw_index_first_info 返回所有申万一级行业
        df_sw1 = ak.sw_index_first_info()
        print(f"   申万一级行业数: {len(df_sw1)}", file=sys.stderr)

        for _, row in df_sw1.iterrows():
            industry_name = str(row.get("行业名称", ""))
            industry_code = str(row.get("行业代码", ""))

            if not industry_name:
                continue

            # 对该行业获取成分股
            try:
                df_cons = ak.sw_index_third_cons(symbol=industry_code)
                for _, crow in df_cons.iterrows():
                    stock_code = str(crow.get("stock_code", "")).strip()
                    stock_name = str(crow.get("stock_name", "")).strip()
                    symbol = _plain_symbol(stock_code)
                    if len(symbol) != 6:
                        continue

                    if symbol not in sw_map:
                        sw_map[symbol] = {
                            "industry_l1_sw": industry_name,
                            "industry_l2_sw": "",
                            "name": stock_name,
                        }
                    else:
                        # 同一股票可能属于多个行业？取第一个
                        pass

                print(f"   {industry_name}: {len(df_cons)} 只", file=sys.stderr)
            except Exception as e:
                print(f"   ⚠️ {industry_name} 失败: {e}", file=sys.stderr)
                continue

            time.sleep(0.3)  # 礼貌间隔

    except Exception as e:
        print(f"  ❌ 申万行业获取失败: {e}", file=sys.stderr)

    return sw_map


def fetch_citic_industry_map(ak) -> Dict[str, dict]:
    """
    获取中信行业分类。

    中信行业分类也是 A 股常用的行业分类标准。
    """
    citic_map: Dict[str, dict] = {}

    try:
        # 尝试获取中信行业成分，如果不可用则跳过
        # 中信行业 API 在新版 akshare 中可能位置不同
        pass
    except Exception:
        pass

    return citic_map


def main():
    ak = import_akshare()

    output_dir = PROJECT / "data" / "features" / "industry"
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / "industry_map.csv"
    manifest_path = PROJECT / "data" / "fetch_manifest_industry.jsonl"

    print("📊 获取申万行业分类...", file=sys.stderr)
    sw_map = fetch_sw_industry_map(ak)
    print(f"   申万行业覆盖: {len(sw_map)} 只股票", file=sys.stderr)

    # 加载现有 industry 数据
    existing_map: Dict[str, dict] = {}
    baostock_path = output_dir / "baostock_industry.csv"
    if baostock_path.exists():
        with baostock_path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol", "")
                if sym:
                    existing_map[sym] = row

    print(f"   已有 BaoStock 行业: {len(existing_map)} 只", file=sys.stderr)

    # 合并
    all_symbols = set()
    all_symbols.update(existing_map.keys())
    all_symbols.update(sw_map.keys())

    update_date = _timestamp()[:10]

    rows = []
    for sym in sorted(all_symbols):
        existing = existing_map.get(sym, {})
        sw = sw_map.get(sym, {})

        row = {
            "symbol": sym,
            "ts_code": existing.get("code", _ts_code(sym)),
            "name": existing.get("name", sw.get("name", "")),
            "industry_source_baostock": existing.get("industry", ""),
            "industry_source_baostock_l2": existing.get("industry_classification", ""),
            "industry_l1_sw": sw.get("industry_l1_sw", ""),
            "industry_l2_sw": sw.get("industry_l2_sw", ""),
            "update_date": update_date,
        }
        rows.append(row)

    # 写 CSV
    fields = [
        "symbol", "ts_code", "name",
        "industry_source_baostock", "industry_source_baostock_l2",
        "industry_l1_sw", "industry_l2_sw",
        "update_date",
    ]
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    # 写 sidecar
    sidecar_path = output_path.with_suffix(output_path.suffix + ".meta.json")
    sidecar = {
        "created_at": _timestamp(),
        "source": "akshare_shenwan_baostock",
        "feature": "industry_classification",
        "total_symbols": len(rows),
        "sources": ["baostock_csrc", "akshare_shenwan_l1"],
        "fields": fields,
    }
    with sidecar_path.open("w", encoding="utf-8") as f:
        json.dump(sidecar, f, ensure_ascii=False, indent=2)

    # 写 manifest
    with manifest_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({
            "created_at": _timestamp(),
            "status": "success",
            "feature": "industry_classification",
            "total_symbols": len(rows),
            "baostock_count": len(existing_map),
            "shenwan_count": len(sw_map),
            "output_path": str(output_path),
        }, ensure_ascii=False) + "\n")

    print(f"\n✅ 行业分类增强完成", file=sys.stderr)
    print(f"   总计: {len(rows)} 只股票", file=sys.stderr)
    print(f"   BaoStock 行业: {len(existing_map)} 只", file=sys.stderr)
    print(f"   申万一级行业: {len(sw_map)} 只", file=sys.stderr)
    print(f"   输出: {output_path}", file=sys.stderr)


if __name__ == "__main__":
    main()
