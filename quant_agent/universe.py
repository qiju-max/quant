import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from .data import _load_symbol
from .data_sources import _plain_symbol, _ts_code, fetch_stock_basic


@dataclass(frozen=True)
class UniverseSummary:
    input_files: int
    selected: int
    output_path: str
    metadata_path: str
    rejected_path: str
    filters: Dict[str, object]


def build_universe(
    data_dir: Path,
    output_path: Path,
    metadata_path: Path,
    rejected_path: Optional[Path] = None,
    source: str = "both",
    min_trading_days: int = 250,
    min_avg_volume: float = 0.0,
    min_list_days: int = 250,
    max_stale_days: Optional[int] = None,
    as_of_date: Optional[str] = None,
    exclude_st: bool = True,
    exclude_bj: bool = True,
    refresh_metadata: bool = False,
    offline: bool = False,
    tushare_token: Optional[str] = None,
) -> UniverseSummary:
    if not offline and (refresh_metadata or not metadata_path.exists()):
        fetch_stock_basic(source=source, output_path=metadata_path, tushare_token=tushare_token)

    metadata = _load_metadata(metadata_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rejected_path = rejected_path or output_path.with_suffix(".rejected.jsonl")
    rejected_path.parent.mkdir(parents=True, exist_ok=True)

    selected: List[dict] = []
    rejected: List[dict] = []
    input_files = 0

    for path in sorted(data_dir.glob("*.csv")):
        input_files += 1
        symbol = _plain_symbol(path.stem)
        meta = metadata.get(symbol, _default_meta(symbol))
        reason = _reject_reason(
            path=path,
            symbol=symbol,
            meta=meta,
            min_trading_days=min_trading_days,
            min_avg_volume=min_avg_volume,
            min_list_days=min_list_days,
            max_stale_days=max_stale_days,
            as_of_date=as_of_date,
            exclude_st=exclude_st,
            exclude_bj=exclude_bj,
        )
        if reason:
            rejected.append({"symbol": symbol, "reason": reason, **meta})
        else:
            stats = _daily_stats(path)
            selected.append({"symbol": symbol, **meta, **stats})

    _write_universe(output_path, selected)
    _write_rejections(rejected_path, rejected)
    return UniverseSummary(
        input_files=input_files,
        selected=len(selected),
        output_path=str(output_path),
        metadata_path=str(metadata_path),
        rejected_path=str(rejected_path),
        filters={
            "min_trading_days": min_trading_days,
            "min_avg_volume": min_avg_volume,
            "min_list_days": min_list_days,
            "max_stale_days": max_stale_days,
            "as_of_date": as_of_date,
            "exclude_st": exclude_st,
            "exclude_bj": exclude_bj,
        },
    )


def load_universe_symbols(path: Path) -> List[str]:
    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return [row["symbol"] for row in reader if row.get("symbol")]


def build_universe_with_delisted(
    live_data_dir: Path,
    delisted_data_dir: Path,
    live_metadata_path: Path,
    delisted_metadata_path: Path,
    output_path: Path,
    rejected_path: Optional[Path] = None,
    min_trading_days: int = 250,
    min_avg_volume: float = 0.0,
    exclude_st: bool = True,
    exclude_bj: bool = True,
) -> UniverseSummary:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rejected_path = rejected_path or output_path.with_suffix(".rejected.jsonl")
    rejected_path.parent.mkdir(parents=True, exist_ok=True)

    selected: List[dict] = []
    rejected: List[dict] = []
    input_files = 0

    for data_dir, metadata_path, is_delisted in (
        (live_data_dir, live_metadata_path, False),
        (delisted_data_dir, delisted_metadata_path, True),
    ):
        metadata = _load_metadata(metadata_path)
        for path in sorted(data_dir.glob("*.csv")):
            input_files += 1
            symbol = _plain_symbol(path.stem)
            meta = metadata.get(symbol, _default_meta(symbol))
            # Delisted stocks: don't filter by stale data, listing recency, or "退" name;
            # but still filter ST, BJ, min trading days, and min volume.
            reason = _reject_reason(
                path=path,
                symbol=symbol,
                meta=meta,
                min_trading_days=min_trading_days,
                min_avg_volume=min_avg_volume,
                min_list_days=0 if is_delisted else 250,
                max_stale_days=None if is_delisted else None,
                as_of_date=None,
                exclude_st=(exclude_st and not is_delisted),  # don't filter "退" for delisted
                exclude_bj=exclude_bj,
            )
            row = {"symbol": symbol, "is_delisted": int(is_delisted), **meta}
            if reason:
                rejected.append({**row, "reason": reason})
            else:
                selected.append({**row, **_daily_stats(path)})

    _write_universe(output_path, selected)
    _write_rejections(rejected_path, rejected)
    return UniverseSummary(
        input_files=input_files,
        selected=len(selected),
        output_path=str(output_path),
        metadata_path=f"{live_metadata_path},{delisted_metadata_path}",
        rejected_path=str(rejected_path),
        filters={
            "min_trading_days": min_trading_days,
            "min_avg_volume": min_avg_volume,
            "exclude_st": exclude_st,
            "exclude_bj": exclude_bj,
            "include_delisted": True,
        },
    )


def _reject_reason(
    path: Path,
    symbol: str,
    meta: dict,
    min_trading_days: int,
    min_avg_volume: float,
    min_list_days: int,
    max_stale_days: Optional[int],
    as_of_date: Optional[str],
    exclude_st: bool,
    exclude_bj: bool,
) -> Optional[str]:
    name = meta.get("name", "")
    ts_code = meta.get("ts_code") or _ts_code(symbol)
    if exclude_bj and (ts_code.endswith(".BJ") or symbol.startswith(("4", "8"))):
        return "bj_market"
    if exclude_st and ("ST" in name.upper() or "退" in name):
        return "st_or_delisting_risk"
    if as_of_date and meta.get("list_date"):
        if _days_between(meta["list_date"], as_of_date) < min_list_days:
            return "listed_too_recently"

    stats = _daily_stats(path)
    if stats["trading_days"] < min_trading_days:
        return "too_few_trading_days"
    if as_of_date and max_stale_days is not None and stats["end_date"]:
        if _days_between(stats["end_date"], as_of_date) > max_stale_days:
            return "stale_last_trade"
    if stats["avg_volume"] < min_avg_volume:
        return "low_average_volume"
    return None


def _daily_stats(path: Path) -> dict:
    bars = _load_symbol(path)
    if not bars:
        return {"trading_days": 0, "start_date": "", "end_date": "", "avg_volume": 0.0}
    avg_volume = sum(bar.volume for bar in bars) / len(bars)
    return {
        "trading_days": len(bars),
        "start_date": bars[0].date,
        "end_date": bars[-1].date,
        "avg_volume": round(avg_volume, 2),
    }


def _load_metadata(path: Path) -> Dict[str, dict]:
    if not path.exists():
        return {}
    with path.open("r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return {
            _plain_symbol(row.get("symbol") or row.get("ts_code") or ""): {
                "ts_code": row.get("ts_code") or _ts_code(row.get("symbol") or ""),
                "name": row.get("name") or "",
                "market": row.get("market") or "",
                "list_date": row.get("list_date") or "",
                "delist_date": row.get("delist_date") or "",
            }
            for row in reader
            if row.get("symbol") or row.get("ts_code")
        }


def _default_meta(symbol: str) -> dict:
    return {"ts_code": _ts_code(symbol), "name": "", "market": "", "list_date": ""}


def _write_universe(path: Path, rows: List[dict]) -> None:
    fieldnames = ["symbol", "ts_code", "name", "market", "list_date", "trading_days", "start_date", "end_date", "avg_volume"]
    if any("is_delisted" in row for row in rows):
        fieldnames.append("is_delisted")
    if any(row.get("delist_date", "") for row in rows):
        fieldnames.append("delist_date")
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({name: row.get(name, "") for name in fieldnames})


def _write_rejections(path: Path, rows: List[dict]) -> None:
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _days_between(start: str, end: str) -> int:
    from datetime import date

    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    return (end_date - start_date).days
