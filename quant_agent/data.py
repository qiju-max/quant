import csv
import json
from pathlib import Path
from typing import Dict, List, Optional

from .models import DailyBar


REQUIRED_COLUMNS = {"date", "open", "high", "low", "close", "volume"}


def load_daily_data(data_dir: Path, symbols: Optional[List[str]] = None) -> Dict[str, List[DailyBar]]:
    if not data_dir.exists():
        raise FileNotFoundError(f"Daily data directory does not exist: {data_dir}")

    symbol_filter = set(symbols) if symbols else None
    data: Dict[str, List[DailyBar]] = {}
    for path in sorted(data_dir.glob("*.csv")):
        symbol = path.stem
        if symbol_filter is not None and symbol not in symbol_filter:
            continue
        bars = _load_symbol(path)
        if len(bars) >= 80:
            data[symbol] = bars
    if not data:
        raise ValueError(f"No usable daily CSV files found in {data_dir}")
    return data


def load_daily_csv(path: Path) -> List[DailyBar]:
    return _load_symbol(path)


def summarize_data_metadata(data_dir: Path, symbols: Optional[List[str]] = None) -> Dict[str, object]:
    symbol_filter = set(symbols) if symbols else None
    records = []
    for path in sorted(data_dir.glob("*.csv.meta.json")):
        symbol = path.name.split(".csv.meta.json", 1)[0]
        if symbol_filter is not None and symbol not in symbol_filter:
            continue
        try:
            records.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    if not records:
        return {"available": False, "symbols_with_metadata": 0, "sources": [], "adjustments": []}
    return {
        "available": True,
        "symbols_with_metadata": len(records),
        "sources": sorted({record.get("source", "") for record in records if record.get("source")}),
        "adjustments": sorted({record.get("adjust", "") for record in records if record.get("adjust")}),
        "start_date": min(record.get("start_date", "") for record in records if record.get("start_date")),
        "end_date": max(record.get("end_date", "") for record in records if record.get("end_date")),
    }


def _load_symbol(path: Path) -> List[DailyBar]:
    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not REQUIRED_COLUMNS.issubset(reader.fieldnames):
            missing = REQUIRED_COLUMNS.difference(reader.fieldnames or [])
            raise ValueError(f"{path} missing columns: {sorted(missing)}")

        bars = []
        for row in reader:
            if not row.get("date"):
                continue
            try:
                bars.append(
                    DailyBar(
                        date=row["date"],
                        open=float(row["open"]),
                        high=float(row["high"]),
                        low=float(row["low"]),
                        close=float(row["close"]),
                        volume=float(row["volume"]),
                        amount=_optional_float(row, "amount"),
                        turnover=_optional_float(row, "turn", "turnover", "turnover_rate"),
                        tradestatus=_optional_int(row, "tradestatus"),
                        pct_chg=_optional_float(row, "pctChg", "pct_chg"),
                        pe_ttm=_optional_float(row, "peTTM", "pe_ttm"),
                        pb_mrq=_optional_float(row, "pbMRQ", "pb_mrq", "pb"),
                        ps_ttm=_optional_float(row, "psTTM", "ps_ttm"),
                        pcf_ncf_ttm=_optional_float(row, "pcfNcfTTM", "pcf_ncf_ttm"),
                        is_st=_optional_int(row, "isST", "is_st"),
                        limit_up=_optional_float(row, "limit_up"),
                        limit_down=_optional_float(row, "limit_down"),
                        is_hs300=_optional_int(row, "is_hs300"),
                        is_zz500=_optional_int(row, "is_zz500"),
                        is_zz1000=_optional_int(row, "is_zz1000"),
                        roe_avg=_optional_float(row, "roeAvg", "roe_avg"),
                        np_margin=_optional_float(row, "npMargin", "np_margin"),
                        gp_margin=_optional_float(row, "gpMargin", "gp_margin"),
                        yoy_ni=_optional_float(row, "YOYNI", "yoy_ni"),
                        liability_to_asset=_optional_float(row, "liabilityToAsset", "liability_to_asset"),
                        cfo_to_np=_optional_float(row, "CFOToNP", "cfo_to_np"),
                        asset_turn_ratio=_optional_float(row, "AssetTurnRatio", "asset_turn_ratio"),
                        total_mv=_optional_float(row, "total_mv", "totalMv"),
                        circ_mv=_optional_float(row, "circ_mv", "circMv"),
                        industry_l1=_optional_str(row, "industry_l1", "industryL1", "industry_shenwan_l1", "industry_l1_sw"),
                        industry_code_l1=_optional_str(row, "industry_code_l1", "industryCodeL1", "industry_shenwan_code", "industry_code_sw"),
                        financial_pub_date=_optional_str(row, "financial_pub_date", "pubDate"),
                        financial_report_date=_optional_str(row, "financial_report_date", "statDate"),
                    )
                )
            except (TypeError, ValueError):
                continue
    return sorted(bars, key=lambda bar: bar.date)


def _optional_float(row: dict, *keys: str) -> Optional[float]:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            try:
                return float(value)
            except ValueError:
                return None
    return None


def _optional_int(row: dict, *keys: str) -> Optional[int]:
    value = _optional_float(row, *keys)
    return int(value) if value is not None else None


def _optional_str(row: dict, *keys: str) -> Optional[str]:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value)
    return None
