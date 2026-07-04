import csv
import json
import sys
import time
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .config import get_config_value


@dataclass(frozen=True)
class FetchSummary:
    source: str
    requested: int
    succeeded: int
    skipped: int
    failed: int
    output_dir: str
    manifest_path: str
    failures_path: str
    failures: List[str]


def fetch_daily_data(
    source: str,
    output_dir: Path,
    start_date: str,
    end_date: str,
    adjust: str = "",
    limit: int = 100,
    symbols: Optional[List[str]] = None,
    sleep_seconds: float = 65.0,
    tushare_token: Optional[str] = None,
    force: bool = False,
    min_rows: int = 80,
) -> FetchSummary:
    source = source.lower()
    if source not in {"akshare", "tushare", "both"}:
        raise ValueError("source must be one of: akshare, tushare, both")

    output_dir.mkdir(parents=True, exist_ok=True)
    log_dir = output_dir.parent
    log_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = log_dir / "fetch_manifest.jsonl"
    failures_path = log_dir / "fetch_failures.jsonl"
    requested_symbols = symbols or _load_universe(source, limit, tushare_token)
    requested_symbols = requested_symbols[:limit]
    failures: List[str] = []
    succeeded = 0
    skipped = 0

    for symbol in requested_symbols:
        plain_symbol = _plain_symbol(symbol)
        output_path = output_dir / f"{plain_symbol}.csv"
        started_at = _timestamp()
        try:
            existing = _csv_coverage(output_path)
            if not force and existing and existing["rows"] >= min_rows and _covers_requested_range(existing, start_date, end_date):
                skipped += 1
                _append_jsonl(
                    manifest_path,
                    {
                        "created_at": started_at,
                        "symbol": plain_symbol,
                        "status": "skipped",
                        "reason": "existing_csv_covers_requested_range",
                        "path": str(output_path),
                        **existing,
                    },
                )
                continue
            rows = _fetch_symbol(source, symbol, start_date, end_date, adjust, tushare_token)
            if len(rows) < min_rows:
                raise ValueError(f"too few rows: {len(rows)}")
            _write_daily_csv(output_path, rows)
            _write_sidecar(
                output_path,
                {
                    "created_at": started_at,
                    "symbol": plain_symbol,
                    "source": source,
                    "adjust": adjust or "none",
                    "requested_start_date": _iso_date(start_date),
                    "requested_end_date": _iso_date(end_date),
                    "rows": len(rows),
                    "start_date": rows[0]["date"],
                    "end_date": rows[-1]["date"],
                },
            )
            succeeded += 1
            _append_jsonl(
                manifest_path,
                {
                    "created_at": started_at,
                    "symbol": plain_symbol,
                    "status": "success",
                    "source": source,
                    "adjust": adjust,
                    "path": str(output_path),
                    "rows": len(rows),
                    "start_date": rows[0]["date"],
                    "end_date": rows[-1]["date"],
                },
            )
        except Exception as exc:
            error = f"{symbol}: {exc!r}"
            failures.append(error)
            failure_record = {
                "created_at": started_at,
                "symbol": plain_symbol,
                "status": "failed",
                "source": source,
                "adjust": adjust,
                "error": repr(exc),
            }
            _append_jsonl(manifest_path, failure_record)
            _append_jsonl(failures_path, failure_record)
        time.sleep(sleep_seconds)

    return FetchSummary(
        source=source,
        requested=len(requested_symbols),
        succeeded=succeeded,
        skipped=skipped,
        failed=len(failures),
        output_dir=str(output_dir),
        manifest_path=str(manifest_path),
        failures_path=str(failures_path),
        failures=failures,
    )


def fetch_stock_basic(
    source: str,
    output_path: Path,
    tushare_token: Optional[str] = None,
) -> Dict[str, int]:
    source = source.lower()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if source in {"tushare", "both"}:
        try:
            rows = _tushare_stock_basic_rows(tushare_token)
            _write_stock_basic(output_path, rows)
            return {"rows": len(rows), "path": str(output_path)}
        except Exception:
            if source == "tushare":
                raise
    rows = _akshare_stock_basic_rows()
    _write_stock_basic(output_path, rows)
    return {"rows": len(rows), "path": str(output_path)}


def fetch_delisted_stock_metadata(
    output_path: Path,
    years_back: int = 5,
    tushare_token: Optional[str] = None,
) -> Dict[str, object]:
    """Discover delisted A-share stocks from the past `years_back` years.

    Uses three AKShare endpoints and optionally Tushare for list_date enrichment.
    Output CSV fields: symbol, ts_code, name, market, list_date, delist_date.
    """
    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows: List[dict] = []
    seen: set = set()

    # 1) Shanghai delisted (上交所退市)
    try:
        ak = _import_akshare()
        sh_df = ak.stock_info_sh_delist(symbol="全部")
        for row in _records(sh_df):
            code = str(row.get("公司代码") or row.get("code") or "")
            name = str(row.get("公司简称") or row.get("name") or "")
            delist_raw = str(row.get("终止上市日期") or row.get("delist_date") or row.get("date") or "")
            delist_date = _iso_date(delist_raw) if delist_raw else ""
            symbol = _plain_symbol(code)
            if not symbol or not _is_a_share_code(symbol):
                continue
            if symbol in seen:
                continue
            # Filter BEJ
            ts_code = _ts_code(symbol)
            if ts_code.endswith(".BJ") or symbol.startswith(("4", "8")):
                continue
            seen.add(symbol)
            rows.append({
                "symbol": symbol,
                "ts_code": ts_code,
                "name": name,
                "market": "SH",
                "list_date": "",
                "delist_date": delist_date,
            })
    except Exception:
        pass  # AKShare may not have this endpoint; non-fatal

    # 2) Shenzhen delisted (深交所退市)
    try:
        sz_df = ak.stock_info_sz_delist(symbol="终止上市公司")
        for row in _records(sz_df):
            code = str(row.get("证券代码") or row.get("code") or row.get("symbol") or "")
            name = str(row.get("证券简称") or row.get("name") or "")
            delist_raw = str(row.get("终止上市日期") or row.get("delist_date") or row.get("date") or "")
            delist_date = _iso_date(delist_raw) if delist_raw else ""
            symbol = _plain_symbol(code)
            if not symbol or not _is_a_share_code(symbol):
                continue
            if symbol in seen:
                continue
            ts_code = _ts_code(symbol)
            if ts_code.endswith(".BJ") or symbol.startswith(("4", "8")):
                continue
            seen.add(symbol)
            rows.append({
                "symbol": symbol,
                "ts_code": ts_code,
                "name": name,
                "market": "SZ",
                "list_date": "",
                "delist_date": delist_date,
            })
    except Exception:
        pass

    # 3) Eastmoney NETS / delisted board (两网及退市)
    try:
        em_df = ak.stock_zh_a_stop_em()
        for row in _records(em_df):
            code = str(row.get("f12") or row.get("code") or row.get("symbol") or row.get("证券代码") or "")
            name = str(row.get("f14") or row.get("name") or row.get("证券简称") or "")
            delist_raw = str(row.get("delist_date") or row.get("终止上市日期") or "")
            delist_date = _iso_date(delist_raw) if delist_raw else ""
            symbol = _plain_symbol(code)
            if not symbol or not _is_a_share_code(symbol):
                continue
            if symbol in seen:
                continue
            ts_code = _ts_code(symbol)
            if ts_code.endswith(".BJ") or symbol.startswith(("4", "8")):
                continue
            seen.add(symbol)
            rows.append({
                "symbol": symbol,
                "ts_code": ts_code,
                "name": name,
                "market": "",
                "list_date": "",
                "delist_date": delist_date,
            })
    except Exception:
        pass

    if not rows:
        return {"rows": 0, "path": str(output_path), "warning": "no delisted stocks found from any source"}

    # 4) Optional: enrich with Tushare list_date
    if tushare_token:
        try:
            ts = _import_tushare()
            pro = ts.pro_api(_token(tushare_token))
            df = pro.stock_basic(exchange="", list_status="D",
                                 fields="ts_code,symbol,name,list_date,delist_date")
            tushare_by_symbol: Dict[str, dict] = {}
            for row in _records(df):
                sym = _plain_symbol(str(row.get("symbol") or row.get("ts_code") or ""))
                if sym:
                    tushare_by_symbol[sym] = row
            for r in rows:
                sym = r["symbol"]
                if sym in tushare_by_symbol:
                    tr = tushare_by_symbol[sym]
                    if not r["list_date"]:
                        r["list_date"] = _iso_date(tr.get("list_date") or "")
                    if not r["delist_date"]:
                        r["delist_date"] = _iso_date(tr.get("delist_date") or "")
                    if not r["name"]:
                        r["name"] = str(tr.get("name") or "")
        except Exception:
            pass

    # Filter to recent delistings
    cutoff = f"{2000 + (time.localtime().tm_year - 2000) - years_back}0101"
    filtered = [r for r in rows if r["delist_date"] >= cutoff] if years_back > 0 else rows
    if not filtered:
        return {"rows": 0, "path": str(output_path),
                "warning": f"no delisted stocks after {cutoff} (all {len(rows)} are older)"}

    # Write CSV
    fieldnames = ["symbol", "ts_code", "name", "market", "list_date", "delist_date"]
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in filtered:
            writer.writerow({k: row.get(k, "") for k in fieldnames})

    # Sidecar
    _write_sidecar(output_path, {
        "created_at": _timestamp(),
        "source": "akshare+tushare",
        "years_back": years_back,
        "cutoff_date": cutoff,
        "total_found": len(rows),
        "after_cutoff": len(filtered),
        "fields": fieldnames,
    })

    return {
        "rows": len(filtered),
        "path": str(output_path),
        "total_found": len(rows),
        "cutoff_date": cutoff,
    }


def fetch_index_data(
    ts_code: str,
    output_path: Path,
    start_date: str,
    end_date: str,
    source: str = "tushare",
    tushare_token: Optional[str] = None,
) -> Dict[str, object]:
    source = source.lower()
    if source != "tushare":
        raise ValueError("fetch_index_data currently supports source='tushare'")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = _fetch_tushare_index(ts_code, start_date, end_date, tushare_token)
    if len(rows) < 2:
        raise ValueError(f"too few index rows: {len(rows)}")
    _write_daily_csv(output_path, rows)
    _write_sidecar(
        output_path,
        {
            "created_at": _timestamp(),
            "symbol": ts_code,
            "source": source,
            "adjust": "index",
            "requested_start_date": _iso_date(start_date),
            "requested_end_date": _iso_date(end_date),
            "rows": len(rows),
            "start_date": rows[0]["date"],
            "end_date": rows[-1]["date"],
        },
    )
    return {
        "source": source,
        "ts_code": ts_code,
        "rows": len(rows),
        "path": str(output_path),
        "start_date": rows[0]["date"],
        "end_date": rows[-1]["date"],
    }


def fetch_benchmark_indices(
    output_dir: Path,
    start_date: str,
    end_date: str,
    ts_codes: Optional[List[str]] = None,
    source: str = "tushare",
    tushare_token: Optional[str] = None,
    sleep_seconds: float = 65.0,
) -> Dict[str, object]:
    ts_codes = ts_codes or ["000300.SH", "000905.SH", "000852.SH"]
    output_dir.mkdir(parents=True, exist_ok=True)
    results = []
    failures = []
    for ts_code in ts_codes:
        try:
            result = fetch_index_data(
                ts_code=ts_code,
                output_path=output_dir / f"{ts_code}.csv",
                start_date=start_date,
                end_date=end_date,
                source=source,
                tushare_token=tushare_token,
            )
            results.append(result)
        except Exception as exc:
            failures.append({"ts_code": ts_code, "error": repr(exc)})
        time.sleep(sleep_seconds)
    return {
        "source": source,
        "requested": len(ts_codes),
        "succeeded": len(results),
        "failed": len(failures),
        "output_dir": str(output_dir),
        "results": results,
        "failures": failures,
    }


BAOSTOCK_DAILY_EXT_FIELDS = [
    "date",
    "code",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "adjustflag",
    "turn",
    "tradestatus",
    "pctChg",
    "peTTM",
    "pbMRQ",
    "psTTM",
    "pcfNcfTTM",
    "isST",
]


def fetch_baostock_daily_ext(
    output_dir: Path,
    start_date: str,
    end_date: str,
    symbols: Optional[List[str]] = None,
    universe_path: Optional[Path] = None,
    limit: int = 0,
    sleep_seconds: float = 0.05,
    force: bool = False,
    min_rows: int = 80,
) -> FetchSummary:
    """Fetch free BaoStock valuation, turnover, ST, and trading-status fields."""
    return _fetch_baostock_history(
        output_dir=output_dir,
        start_date=start_date,
        end_date=end_date,
        symbols=symbols,
        universe_path=universe_path,
        limit=limit,
        sleep_seconds=sleep_seconds,
        force=force,
        min_rows=min_rows,
        fields=BAOSTOCK_DAILY_EXT_FIELDS,
        manifest_name="fetch_manifest_baostock_daily_ext.jsonl",
        failures_name="fetch_failures_baostock_daily_ext.jsonl",
        feature_name="baostock_daily_ext",
        adjustflag="3",
    )


def fetch_baostock_adjusted_daily(
    output_dir: Path,
    start_date: str,
    end_date: str,
    adjust: str = "hfq",
    symbols: Optional[List[str]] = None,
    universe_path: Optional[Path] = None,
    limit: int = 0,
    sleep_seconds: float = 0.05,
    force: bool = False,
    min_rows: int = 80,
) -> FetchSummary:
    """Fetch free BaoStock adjusted OHLCV daily bars."""
    adjust = adjust.lower()
    if adjust not in {"qfq", "hfq", "none"}:
        raise ValueError("adjust must be one of: qfq, hfq, none")
    adjustflag = {"hfq": "1", "qfq": "2", "none": "3"}[adjust]
    fields = ["date", "code", "open", "high", "low", "close", "volume", "amount", "adjustflag"]
    return _fetch_baostock_history(
        output_dir=output_dir,
        start_date=start_date,
        end_date=end_date,
        symbols=symbols,
        universe_path=universe_path,
        limit=limit,
        sleep_seconds=sleep_seconds,
        force=force,
        min_rows=min_rows,
        fields=fields,
        manifest_name=f"fetch_manifest_baostock_daily_{adjust}.jsonl",
        failures_name=f"fetch_failures_baostock_daily_{adjust}.jsonl",
        feature_name=f"baostock_daily_{adjust}",
        adjustflag=adjustflag,
        daily_ohlcv=True,
    )


def fetch_baostock_industry(
    output_path: Path,
    universe_path: Optional[Path] = None,
    symbols: Optional[List[str]] = None,
) -> Dict[str, object]:
    """Fetch free BaoStock CSRC industry classification and write a symbol map."""
    bs = _import_baostock()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    target_symbols = None
    if symbols or universe_path:
        target_symbols = {row["symbol"] for row in _load_symbols_from_args(symbols=symbols, universe_path=universe_path)}

    login = bs.login()
    if getattr(login, "error_code", "0") != "0":
        raise RuntimeError(f"BaoStock login failed: {getattr(login, 'error_msg', '')}")
    rows = []
    try:
        rs = bs.query_stock_industry()
        if getattr(rs, "error_code", "0") != "0":
            raise RuntimeError(getattr(rs, "error_msg", "BaoStock industry query failed"))
        fields = list(getattr(rs, "fields", []))
        while rs.next():
            raw = dict(zip(fields, rs.get_row_data()))
            symbol = _plain_symbol(raw.get("code", ""))
            if target_symbols is not None and symbol not in target_symbols:
                continue
            rows.append(
                {
                    "symbol": symbol,
                    "code": raw.get("code", ""),
                    "name": raw.get("code_name", ""),
                    "industry": raw.get("industry", ""),
                    "industry_classification": raw.get("industryClassification", ""),
                    "update_date": _iso_date(raw.get("updateDate", "")),
                }
            )
    finally:
        bs.logout()

    rows.sort(key=lambda row: row["symbol"])
    fields = ["symbol", "code", "name", "industry", "industry_classification", "update_date"]
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    _write_sidecar(
        output_path,
        {
            "created_at": _timestamp(),
            "source": "baostock",
            "feature": "industry",
            "rows": len(rows),
            "update_date": rows[0].get("update_date", "") if rows else "",
        },
    )
    return {"source": "baostock", "rows": len(rows), "path": str(output_path)}


def fetch_baostock_index_members(output_dir: Path) -> Dict[str, object]:
    """Fetch free BaoStock index members for major A-share indices."""
    bs = _import_baostock()
    output_dir.mkdir(parents=True, exist_ok=True)
    index_methods = {
        "000300.SH": ("hs300", "query_hs300_stocks"),
        "000905.SH": ("zz500", "query_zz500_stocks"),
        "000016.SH": ("sz50", "query_sz50_stocks"),
    }
    login = bs.login()
    if getattr(login, "error_code", "0") != "0":
        raise RuntimeError(f"BaoStock login failed: {getattr(login, 'error_msg', '')}")
    results = []
    failures = []
    try:
        for index_code, (slug, method_name) in index_methods.items():
            output_path = output_dir / f"{index_code}.csv"
            try:
                rs = getattr(bs, method_name)()
                if getattr(rs, "error_code", "0") != "0":
                    raise RuntimeError(getattr(rs, "error_msg", f"{method_name} failed"))
                fields = list(getattr(rs, "fields", []))
                rows = []
                while rs.next():
                    raw = dict(zip(fields, rs.get_row_data()))
                    rows.append(
                        {
                            "index_code": index_code,
                            "index_slug": slug,
                            "symbol": _plain_symbol(raw.get("code", "")),
                            "code": raw.get("code", ""),
                            "name": raw.get("code_name", ""),
                            "update_date": _iso_date(raw.get("updateDate", "")),
                        }
                    )
                rows.sort(key=lambda row: row["symbol"])
                fields_out = ["index_code", "index_slug", "symbol", "code", "name", "update_date"]
                with output_path.open("w", newline="", encoding="utf-8") as f:
                    writer = csv.DictWriter(f, fieldnames=fields_out)
                    writer.writeheader()
                    writer.writerows(rows)
                _write_sidecar(
                    output_path,
                    {
                        "created_at": _timestamp(),
                        "source": "baostock",
                        "feature": "index_members",
                        "index_code": index_code,
                        "rows": len(rows),
                        "update_date": rows[0].get("update_date", "") if rows else "",
                    },
                )
                results.append({"index_code": index_code, "rows": len(rows), "path": str(output_path)})
            except Exception as exc:
                failures.append({"index_code": index_code, "error": repr(exc)})
    finally:
        bs.logout()
    return {
        "source": "baostock",
        "requested": len(index_methods),
        "succeeded": len(results),
        "failed": len(failures),
        "output_dir": str(output_dir),
        "results": results,
        "failures": failures,
    }


def fetch_akshare_csindex_members(output_dir: Path, symbols: Optional[List[str]] = None) -> Dict[str, object]:
    """Fetch free CSI index constituents and weights from AKShare/CSIndex."""
    ak = _import_akshare()
    output_dir.mkdir(parents=True, exist_ok=True)
    index_symbols = symbols or ["000852"]
    results = []
    failures = []
    for symbol in index_symbols:
        try:
            members = ak.index_stock_cons_csindex(symbol=symbol)
            weights = ak.index_stock_cons_weight_csindex(symbol=symbol)
            members_path = output_dir / f"{symbol}.CSI.csv"
            weights_path = output_dir / f"{symbol}.CSI.weight.csv"
            _write_records_csv(members_path, _records(members))
            _write_records_csv(weights_path, _records(weights))
            _write_sidecar(
                members_path,
                {
                    "created_at": _timestamp(),
                    "source": "akshare_csindex",
                    "feature": "index_members",
                    "index_code": symbol,
                    "rows": len(_records(members)),
                },
            )
            _write_sidecar(
                weights_path,
                {
                    "created_at": _timestamp(),
                    "source": "akshare_csindex",
                    "feature": "index_member_weights",
                    "index_code": symbol,
                    "rows": len(_records(weights)),
                },
            )
            results.append(
                {
                    "index_code": symbol,
                    "members_rows": len(_records(members)),
                    "weights_rows": len(_records(weights)),
                    "members_path": str(members_path),
                    "weights_path": str(weights_path),
                }
            )
        except Exception as exc:
            failures.append({"index_code": symbol, "error": repr(exc)})
    return {
        "source": "akshare_csindex",
        "requested": len(index_symbols),
        "succeeded": len(results),
        "failed": len(failures),
        "output_dir": str(output_dir),
        "results": results,
        "failures": failures,
    }


BAOSTOCK_FINANCIAL_METHODS = {
    "profit": "query_profit_data",
    "growth": "query_growth_data",
    "operation": "query_operation_data",
    "balance": "query_balance_data",
    "cash_flow": "query_cash_flow_data",
    "dupont": "query_dupont_data",
}


def fetch_baostock_financials(
    output_dir: Path,
    years: List[int],
    quarters: List[int],
    symbols: Optional[List[str]] = None,
    universe_path: Optional[Path] = None,
    limit: int = 0,
    sleep_seconds: float = 0.02,
    force: bool = False,
) -> Dict[str, object]:
    """Fetch free BaoStock quarterly financial indicators by symbol."""
    bs = _import_baostock()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = Path("data") / "fetch_manifest_baostock_financials.jsonl"
    failures_path = Path("data") / "fetch_failures_baostock_financials.jsonl"
    stocks = _load_symbols_from_args(symbols=symbols, universe_path=universe_path, limit=limit)
    requested = len(stocks) * len(years) * len(quarters) * len(BAOSTOCK_FINANCIAL_METHODS)
    succeeded = 0
    skipped = 0
    failed = 0

    login = bs.login()
    if getattr(login, "error_code", "0") != "0":
        raise RuntimeError(f"BaoStock login failed: {getattr(login, 'error_msg', '')}")
    try:
        for stock in stocks:
            symbol = stock["symbol"]
            for feature, method_name in BAOSTOCK_FINANCIAL_METHODS.items():
                feature_dir = output_dir / feature
                feature_dir.mkdir(parents=True, exist_ok=True)
                output_path = feature_dir / f"{symbol}.csv"
                existing = _read_feature_csv_any(output_path) if output_path.exists() and not force else []
                existing_keys = {
                    (row.get("year", ""), row.get("quarter", ""))
                    for row in existing
                }
                rows = list(existing)
                fields = list(rows[0].keys()) if rows else []
                for year in years:
                    for quarter in quarters:
                        key = (str(year), str(quarter))
                        if key in existing_keys:
                            skipped += 1
                            continue
                        started_at = _timestamp()
                        try:
                            method = getattr(bs, method_name)
                            rs = method(code=_baostock_code(symbol), year=year, quarter=quarter)
                            if getattr(rs, "error_code", "0") != "0":
                                raise RuntimeError(getattr(rs, "error_msg", f"{method_name} failed"))
                            rs_fields = list(getattr(rs, "fields", []))
                            fetched = []
                            while rs.next():
                                raw = dict(zip(rs_fields, rs.get_row_data()))
                                raw["symbol"] = symbol
                                raw["year"] = str(year)
                                raw["quarter"] = str(quarter)
                                fetched.append(raw)
                            if fetched:
                                for row in fetched:
                                    for field in row:
                                        if field not in fields:
                                            fields.append(field)
                                rows.extend(fetched)
                            succeeded += 1
                            _append_jsonl(
                                manifest_path,
                                {
                                    "created_at": started_at,
                                    "status": "success",
                                    "source": "baostock",
                                    "feature": f"financial_{feature}",
                                    "symbol": symbol,
                                    "year": year,
                                    "quarter": quarter,
                                    "rows": len(fetched),
                                },
                            )
                        except Exception as exc:
                            failed += 1
                            record = {
                                "created_at": started_at,
                                "status": "failed",
                                "source": "baostock",
                                "feature": f"financial_{feature}",
                                "symbol": symbol,
                                "year": year,
                                "quarter": quarter,
                                "error": repr(exc),
                            }
                            _append_jsonl(manifest_path, record)
                            _append_jsonl(failures_path, record)
                        time.sleep(sleep_seconds)
                if rows:
                    rows.sort(key=lambda row: (row.get("year", ""), row.get("quarter", ""), row.get("pubDate", "")))
                    _write_feature_csv(output_path, rows, fields)
                    _write_feature_meta(
                        output_path,
                        {
                            "created_at": _timestamp(),
                            "source": "baostock",
                            "feature": f"financial_{feature}",
                            "symbol": symbol,
                            "rows": len(rows),
                        },
                    )
    finally:
        bs.logout()
    return {
        "source": "baostock",
        "requested": requested,
        "succeeded": succeeded,
        "skipped": skipped,
        "failed": failed,
        "output_dir": str(output_dir),
        "manifest_path": str(manifest_path),
        "failures_path": str(failures_path),
    }


def generate_calculated_limits(
    daily_ext_dir: Path,
    stock_basic_path: Path,
    output_dir: Path,
    universe_path: Optional[Path] = None,
) -> Dict[str, object]:
    """Generate approximate daily limit-up/down prices from free local fields."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stocks = _load_symbols_from_args(universe_path=universe_path) if universe_path else [
        {"symbol": path.stem, "ts_code": _ts_code(path.stem)}
        for path in sorted(daily_ext_dir.glob("*.csv"))
    ]
    metadata = _load_stock_basic_map(stock_basic_path)
    succeeded = 0
    failed = []
    for stock in stocks:
        symbol = stock["symbol"]
        input_path = daily_ext_dir / f"{symbol}.csv"
        output_path = output_dir / f"{symbol}.csv"
        try:
            if not input_path.exists():
                raise FileNotFoundError(str(input_path))
            meta = metadata.get(symbol, {})
            rows = []
            with input_path.open("r", newline="", encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    rate, reason = _limit_rate_for_symbol(symbol, row.get("date", ""), row.get("isST", ""), meta)
                    preclose = _float_or_none(row.get("preclose"))
                    rows.append(
                        {
                            "date": row.get("date", ""),
                            "symbol": symbol,
                            "preclose": row.get("preclose", ""),
                            "limit_up": _limit_price(preclose, rate, up=True) if preclose is not None else "",
                            "limit_down": _limit_price(preclose, rate, up=False) if preclose is not None else "",
                            "limit_rate": rate,
                            "rule": reason,
                            "isST": row.get("isST", ""),
                            "tradestatus": row.get("tradestatus", ""),
                        }
                    )
            fields = ["date", "symbol", "preclose", "limit_up", "limit_down", "limit_rate", "rule", "isST", "tradestatus"]
            _write_feature_csv(output_path, rows, fields)
            _write_feature_meta(
                output_path,
                {
                    "created_at": _timestamp(),
                    "source": "calculated",
                    "feature": "limit_prices",
                    "symbol": symbol,
                    "rows": len(rows),
                    "start_date": rows[0]["date"] if rows else "",
                    "end_date": rows[-1]["date"] if rows else "",
                },
            )
            succeeded += 1
        except Exception as exc:
            failed.append({"symbol": symbol, "error": repr(exc)})
    return {
        "source": "calculated",
        "requested": len(stocks),
        "succeeded": succeeded,
        "failed": len(failed),
        "output_dir": str(output_dir),
        "failures": failed[:20],
    }


def build_enriched_daily_data(
    price_dir: Path,
    daily_ext_dir: Path,
    limits_dir: Path,
    output_dir: Path,
    universe_path: Optional[Path] = None,
    index_members_dir: Optional[Path] = None,
    financial_dir: Optional[Path] = None,
    daily_basic_dir: Optional[Path] = None,
    industry_dir: Optional[Path] = None,
    delisted_meta_path: Optional[Path] = None,
) -> Dict[str, object]:
    """Merge adjusted OHLCV with local daily features into loader-ready CSV files.

    If delisted_meta_path is provided, tradestatus is forced to 0 for dates on
    or after each stock's delist_date to prevent trading post-delisting.

    If daily_basic_dir / industry_dir are provided, per-day `total_mv` /
    `circ_mv` and a static `industry_l1` / `industry_code_l1` are merged in.
    These are needed for size / industry neutralization and exposure audits.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    stocks = _load_symbols_from_args(universe_path=universe_path) if universe_path else [
        {"symbol": path.stem, "ts_code": _ts_code(path.stem)}
        for path in sorted(price_dir.glob("*.csv"))
    ]

    # Load delisted metadata for tradestatus enforcement
    delisted: Dict[str, str] = {}
    if delisted_meta_path and delisted_meta_path.exists():
        with delisted_meta_path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                sym = row.get("symbol", "")
                dd = row.get("delist_date", "")
                if sym and dd:
                    delisted[sym] = dd
    fields = [
        "date", "open", "high", "low", "close", "volume",
        "amount", "turn", "tradestatus", "pctChg", "peTTM", "pbMRQ",
        "psTTM", "pcfNcfTTM", "isST", "limit_up", "limit_down", "limit_rate",
        "is_hs300", "is_zz500", "is_zz1000",
        "roeAvg", "npMargin", "gpMargin", "YOYNI", "liabilityToAsset", "CFOToNP", "AssetTurnRatio",
        "total_mv", "circ_mv", "industry_l1", "industry_code_l1",
        "financial_pub_date", "financial_report_date",
    ]
    index_flags = _load_index_membership_flags(index_members_dir) if index_members_dir else {}
    industry_map = _load_industry_map_sw(industry_dir) if industry_dir else {}
    succeeded = 0
    failed = []
    for stock in stocks:
        symbol = stock["symbol"]
        flags = index_flags.get(symbol, {})
        industry = industry_map.get(symbol, {})
        try:
            price_rows = _read_rows_by_date(price_dir / f"{symbol}.csv")
            ext_rows = _read_rows_by_date(daily_ext_dir / f"{symbol}.csv")
            limit_rows = _read_rows_by_date(limits_dir / f"{symbol}.csv")
            financial_rows = _load_financial_point_in_time_rows(financial_dir, symbol) if financial_dir else []
            daily_basic_rows = _load_daily_basic_by_date(daily_basic_dir, symbol) if daily_basic_dir else {}
            rows = []
            for date, price in sorted(price_rows.items()):
                ext = ext_rows.get(date, {})
                limits = limit_rows.get(date, {})
                financial = _latest_financial_row(financial_rows, date)
                basic = daily_basic_rows.get(date, {})
                rows.append(
                    {
                        "date": date,
                        "open": price.get("open", ""),
                        "high": price.get("high", ""),
                        "low": price.get("low", ""),
                        "close": price.get("close", ""),
                        "volume": price.get("volume", ""),
                        "amount": ext.get("amount") or price.get("amount", ""),
                        "turn": ext.get("turn", ""),
                        "tradestatus": ext.get("tradestatus", ""),
                        "pctChg": ext.get("pctChg", ""),
                        "peTTM": ext.get("peTTM", ""),
                        "pbMRQ": ext.get("pbMRQ", ""),
                        "psTTM": ext.get("psTTM", ""),
                        "pcfNcfTTM": ext.get("pcfNcfTTM", ""),
                        "isST": ext.get("isST", ""),
                        "limit_up": limits.get("limit_up", ""),
                        "limit_down": limits.get("limit_down", ""),
                        "limit_rate": limits.get("limit_rate", ""),
                        "is_hs300": flags.get("is_hs300", 0),
                        "is_zz500": flags.get("is_zz500", 0),
                        "is_zz1000": flags.get("is_zz1000", 0),
                        "roeAvg": financial.get("roeAvg", ""),
                        "npMargin": financial.get("npMargin", ""),
                        "gpMargin": financial.get("gpMargin", ""),
                        "YOYNI": financial.get("YOYNI", ""),
                        "liabilityToAsset": financial.get("liabilityToAsset", ""),
                        "CFOToNP": financial.get("CFOToNP", ""),
                        "AssetTurnRatio": financial.get("AssetTurnRatio", ""),
                        "total_mv": basic.get("total_mv", ""),
                        "circ_mv": basic.get("circ_mv", ""),
                        "industry_l1": industry.get("industry_l1", ""),
                        "industry_code_l1": industry.get("industry_code_l1", ""),
                        "financial_pub_date": financial.get("pubDate", ""),
                        "financial_report_date": financial.get("statDate", ""),
                    }
                )
            # Enforce tradestatus=0 for delisted stocks on/after delist_date
            delist_date = delisted.get(symbol, "")
            if delist_date:
                for row in rows:
                    if row["date"] >= delist_date:
                        row["tradestatus"] = "0"
                        row["volume"] = "0"
            if not rows:
                raise ValueError("no merged rows")
            output_path = output_dir / f"{symbol}.csv"
            _write_feature_csv(output_path, rows, fields)
            _write_feature_meta(
                output_path,
                {
                    "created_at": _timestamp(),
                    "source": "local_merge",
                    "feature": "enriched_daily",
                    "symbol": symbol,
                    "rows": len(rows),
                    "start_date": rows[0]["date"],
                    "end_date": rows[-1]["date"],
                    "price_dir": str(price_dir),
                    "daily_ext_dir": str(daily_ext_dir),
                    "limits_dir": str(limits_dir),
                    "index_members_dir": str(index_members_dir) if index_members_dir else "",
                    "financial_dir": str(financial_dir) if financial_dir else "",
                    "daily_basic_dir": str(daily_basic_dir) if daily_basic_dir else "",
                    "industry_dir": str(industry_dir) if industry_dir else "",
                },
            )
            succeeded += 1
        except Exception as exc:
            failed.append({"symbol": symbol, "error": repr(exc)})
    return {
        "source": "local_merge",
        "requested": len(stocks),
        "succeeded": succeeded,
        "failed": len(failed),
        "output_dir": str(output_dir),
        "failures": failed[:20],
    }


def _load_index_membership_flags(index_members_dir: Optional[Path]) -> Dict[str, Dict[str, int]]:
    if not index_members_dir or not index_members_dir.exists():
        return {}
    mapping = {
        "000300.SH.csv": "is_hs300",
        "000905.SH.csv": "is_zz500",
        "000852.CSI.csv": "is_zz1000",
    }
    flags: Dict[str, Dict[str, int]] = {}
    for filename, field in mapping.items():
        path = index_members_dir / filename
        if not path.exists():
            continue
        with path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                symbol = _plain_symbol(row.get("symbol") or row.get("成分券代码") or row.get("code") or "")
                if not symbol:
                    continue
                flags.setdefault(symbol, {"is_hs300": 0, "is_zz500": 0, "is_zz1000": 0})[field] = 1
    return flags


def _load_financial_point_in_time_rows(financial_dir: Optional[Path], symbol: str) -> List[dict]:
    if not financial_dir or not financial_dir.exists():
        return []
    sources = {
        "profit": ["roeAvg", "npMargin", "gpMargin"],
        "growth": ["YOYNI"],
        "balance": ["liabilityToAsset"],
        "cash_flow": ["CFOToNP"],
        "operation": ["AssetTurnRatio"],
    }
    by_pub_date: Dict[str, dict] = {}
    for feature, fields in sources.items():
        path = financial_dir / feature / f"{symbol}.csv"
        if not path.exists():
            continue
        with path.open("r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                pub_date = row.get("pubDate", "")
                if not pub_date:
                    continue
                target = by_pub_date.setdefault(pub_date, {"pubDate": pub_date})
                # Capture point-in-time metadata once (same value across all sub-files)
                if "statDate" in row and row["statDate"] and "statDate" not in target:
                    target["statDate"] = row["statDate"]
                for field in fields:
                    if row.get(field, "") != "":
                        target[field] = row.get(field, "")
    return sorted(by_pub_date.values(), key=lambda row: row["pubDate"])


def _load_daily_basic_by_date(daily_basic_dir: Optional[Path], symbol: str) -> Dict[str, dict]:
    """Return {trade_date: row} for a single symbol's daily_basic file.

    Each row exposes `total_mv`/`circ_mv` and is keyed by `trade_date` (ISO).
    """
    if not daily_basic_dir or not daily_basic_dir.exists():
        return {}
    path = daily_basic_dir / f"{symbol}.csv"
    if not path.exists():
        return {}
    by_date: Dict[str, dict] = {}
    with path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            trade_date = _iso_date(row.get("trade_date", ""))
            if not trade_date:
                continue
            by_date[trade_date] = row
    return by_date


def _load_industry_map_sw(industry_dir: Optional[Path]) -> Dict[str, dict]:
    """Return {symbol: row} for the Shenwan L1 industry map.

    Static mapping (no time dimension). Each row exposes `industry_l1_sw`
    and `industry_code_sw`; we rename to `industry_l1` / `industry_code_l1`
    for the enriched output.
    """
    if not industry_dir or not industry_dir.exists():
        return {}
    path = industry_dir / "industry_map_sw.csv"
    if not path.exists():
        return {}
    mapping: Dict[str, dict] = {}
    with path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row.get("symbol", "").strip()
            if not sym:
                continue
            mapping[sym] = {
                "industry_l1": row.get("industry_l1_sw", ""),
                "industry_code_l1": row.get("industry_code_sw", ""),
            }
    return mapping


def _latest_financial_row(rows: List[dict], date: str) -> dict:
    latest = {}
    for row in rows:
        if row.get("pubDate", "") <= date:
            latest = row
        else:
            break
    return latest


def _fetch_baostock_history(
    output_dir: Path,
    start_date: str,
    end_date: str,
    symbols: Optional[List[str]],
    universe_path: Optional[Path],
    limit: int,
    sleep_seconds: float,
    force: bool,
    min_rows: int,
    fields: List[str],
    manifest_name: str,
    failures_name: str,
    feature_name: str,
    adjustflag: str,
    daily_ohlcv: bool = False,
) -> FetchSummary:
    bs = _import_baostock()
    output_dir.mkdir(parents=True, exist_ok=True)
    log_dir = Path("data")
    log_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = log_dir / manifest_name
    failures_path = log_dir / failures_name
    target_stocks = _load_symbols_from_args(symbols=symbols, universe_path=universe_path, limit=limit)

    failures: List[str] = []
    succeeded = 0
    skipped = 0
    login = bs.login()
    if getattr(login, "error_code", "0") != "0":
        raise RuntimeError(f"BaoStock login failed: {getattr(login, 'error_msg', '')}")
    try:
        for stock in target_stocks:
            symbol = stock["symbol"]
            output_path = output_dir / f"{symbol}.csv"
            started_at = _timestamp()
            try:
                existing = _feature_csv_coverage(output_path, "date")
                if (
                    not force
                    and existing
                    and existing["rows"] >= min_rows
                    and _covers_requested_range(existing, start_date, end_date)
                ):
                    skipped += 1
                    _append_jsonl(
                        manifest_path,
                        {
                            "created_at": started_at,
                            "symbol": symbol,
                            "status": "skipped",
                            "reason": "existing_csv_covers_requested_range",
                            "feature": feature_name,
                            "path": str(output_path),
                            **existing,
                        },
                    )
                    continue

                rows = _fetch_baostock_rows(
                    bs=bs,
                    symbol=symbol,
                    fields=fields,
                    start_date=start_date,
                    end_date=end_date,
                    adjustflag=adjustflag,
                    daily_ohlcv=daily_ohlcv,
                )
                if len(rows) < min_rows:
                    raise ValueError(f"too few rows: {len(rows)}")
                _write_feature_csv(output_path, rows, fields)
                _write_feature_meta(
                    output_path,
                    {
                        "created_at": started_at,
                        "symbol": symbol,
                        "source": "baostock",
                        "feature": feature_name,
                        "adjustflag": adjustflag,
                        "rows": len(rows),
                        "start_date": rows[0].get("date", ""),
                        "end_date": rows[-1].get("date", ""),
                    },
                )
                succeeded += 1
                _append_jsonl(
                    manifest_path,
                    {
                        "created_at": started_at,
                        "symbol": symbol,
                        "status": "success",
                        "source": "baostock",
                        "feature": feature_name,
                        "path": str(output_path),
                        "rows": len(rows),
                        "start_date": rows[0].get("date", ""),
                        "end_date": rows[-1].get("date", ""),
                    },
                )
            except Exception as exc:
                error = f"{symbol}: {exc!r}"
                failures.append(error)
                failure_record = {
                    "created_at": started_at,
                    "symbol": symbol,
                    "status": "failed",
                    "source": "baostock",
                    "feature": feature_name,
                    "error": repr(exc),
                }
                _append_jsonl(manifest_path, failure_record)
                _append_jsonl(failures_path, failure_record)
            time.sleep(sleep_seconds)
    finally:
        bs.logout()

    return FetchSummary(
        source="baostock",
        requested=len(target_stocks),
        succeeded=succeeded,
        skipped=skipped,
        failed=len(failures),
        output_dir=str(output_dir),
        manifest_path=str(manifest_path),
        failures_path=str(failures_path),
        failures=failures,
    )


def _fetch_baostock_rows(
    bs,
    symbol: str,
    fields: List[str],
    start_date: str,
    end_date: str,
    adjustflag: str,
    daily_ohlcv: bool,
) -> List[dict]:
    code = _baostock_code(symbol)
    rs = bs.query_history_k_data_plus(
        code,
        ",".join(fields),
        start_date=_iso_date(start_date),
        end_date=_iso_date(end_date),
        frequency="d",
        adjustflag=adjustflag,
    )
    if getattr(rs, "error_code", "0") != "0":
        raise RuntimeError(getattr(rs, "error_msg", "BaoStock query failed"))
    rows = []
    while rs.next():
        raw = dict(zip(fields, rs.get_row_data()))
        row = {field: raw.get(field, "") for field in fields}
        row["date"] = _iso_date(row.get("date", ""))
        if daily_ohlcv:
            row = _normalize_baostock_daily_row(row, fields)
        rows.append(row)
    return sorted(rows, key=lambda item: item.get("date", ""))


def _normalize_baostock_daily_row(row: dict, fields: List[str]) -> dict:
    normalized = {}
    for field in fields:
        value = row.get(field, "")
        if field in {"open", "high", "low", "close", "volume", "amount"}:
            value = _float_or_blank(value)
        normalized[field] = value
    return normalized


def _load_universe(source: str, limit: int, tushare_token: Optional[str]) -> List[str]:
    if source in {"tushare", "both"}:
        try:
            return _tushare_universe(tushare_token)[:limit]
        except Exception:
            if source == "tushare":
                raise
    return _akshare_universe()[:limit]


def _fetch_symbol(
    source: str,
    symbol: str,
    start_date: str,
    end_date: str,
    adjust: str,
    tushare_token: Optional[str],
) -> List[dict]:
    if source == "tushare":
        return _fetch_tushare(symbol, start_date, end_date, adjust, tushare_token)
    if source == "akshare":
        return _fetch_akshare(symbol, start_date, end_date, adjust)

    tushare_error = None
    try:
        return _fetch_tushare(symbol, start_date, end_date, adjust, tushare_token)
    except Exception as exc:
        tushare_error = exc
    try:
        return _fetch_akshare(_plain_symbol(symbol), start_date, end_date, adjust)
    except Exception as exc:
        raise RuntimeError(f"tushare failed: {tushare_error!r}; akshare failed: {exc!r}") from exc


def _akshare_universe() -> List[str]:
    ak = _import_akshare()
    df = ak.stock_zh_a_spot_em()
    codes = _column_values(df, ["代码", "code", "symbol"])
    return [_plain_symbol(str(code)) for code in codes if _is_a_share_code(str(code))]


def _tushare_universe(tushare_token: Optional[str]) -> List[str]:
    rows = _tushare_stock_basic_rows(tushare_token)
    return [row["ts_code"] for row in rows if _is_a_share_code(row["ts_code"])]


def _tushare_stock_basic_rows(tushare_token: Optional[str]) -> List[dict]:
    ts = _import_tushare()
    pro = ts.pro_api(_token(tushare_token))
    df = pro.stock_basic(exchange="", list_status="L", fields="ts_code,symbol,name,market,list_date")
    rows = []
    for row in _records(df):
        ts_code = str(row.get("ts_code") or "")
        if not _is_a_share_code(ts_code):
            continue
        rows.append(
            {
                "symbol": _plain_symbol(ts_code),
                "ts_code": ts_code,
                "name": str(row.get("name") or ""),
                "market": str(row.get("market") or ""),
                "list_date": _iso_date(row.get("list_date") or ""),
            }
        )
    return rows


def _akshare_stock_basic_rows() -> List[dict]:
    ak = _import_akshare()
    df = ak.stock_zh_a_spot_em()
    rows = []
    for row in _records(df):
        symbol = str(row.get("代码") or row.get("code") or row.get("symbol") or "")
        name = str(row.get("名称") or row.get("name") or "")
        if not _is_a_share_code(symbol):
            continue
        rows.append(
            {
                "symbol": _plain_symbol(symbol),
                "ts_code": _ts_code(symbol),
                "name": name,
                "market": "",
                "list_date": "",
            }
        )
    return rows


def _fetch_akshare(symbol: str, start_date: str, end_date: str, adjust: str) -> List[dict]:
    ak = _import_akshare()
    df = ak.stock_zh_a_hist(
        symbol=_plain_symbol(symbol),
        period="daily",
        start_date=_compact_date(start_date),
        end_date=_compact_date(end_date),
        adjust=adjust,
    )
    rows = []
    for row in _records(df):
        rows.append(
            {
                "date": _iso_date(row.get("日期") or row.get("date")),
                "open": row.get("开盘") or row.get("open"),
                "high": row.get("最高") or row.get("high"),
                "low": row.get("最低") or row.get("low"),
                "close": row.get("收盘") or row.get("close"),
                "volume": row.get("成交量") or row.get("volume"),
            }
        )
    return _clean_rows(rows)


def _fetch_tushare(
    symbol: str,
    start_date: str,
    end_date: str,
    adjust: str,
    tushare_token: Optional[str],
) -> List[dict]:
    ts = _import_tushare()
    token = _token(tushare_token)
    pro = ts.pro_api(token)
    ts_code = _ts_code(symbol)
    if adjust:
        df = ts.pro_bar(
            api=pro,
            ts_code=ts_code,
            adj=adjust,
            start_date=_compact_date(start_date),
            end_date=_compact_date(end_date),
        )
    else:
        df = pro.daily(ts_code=ts_code, start_date=_compact_date(start_date), end_date=_compact_date(end_date))
    rows = []
    for row in _records(df):
        rows.append(
            {
                "date": _iso_date(row.get("trade_date")),
                "open": row.get("open"),
                "high": row.get("high"),
                "low": row.get("low"),
                "close": row.get("close"),
                "volume": row.get("vol") or row.get("volume"),
            }
        )
    return _clean_rows(rows)


def _fetch_tushare_index(
    ts_code: str,
    start_date: str,
    end_date: str,
    tushare_token: Optional[str],
) -> List[dict]:
    ts = _import_tushare()
    pro = ts.pro_api(_token(tushare_token))
    df = pro.index_daily(ts_code=ts_code, start_date=_compact_date(start_date), end_date=_compact_date(end_date))
    rows = []
    for row in _records(df):
        rows.append(
            {
                "date": _iso_date(row.get("trade_date")),
                "open": row.get("open"),
                "high": row.get("high"),
                "low": row.get("low"),
                "close": row.get("close"),
                "volume": row.get("vol") or 0,
            }
        )
    return _clean_rows(rows)


def _write_daily_csv(path: Path, rows: Iterable[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["date", "open", "high", "low", "close", "volume"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _write_sidecar(path: Path, record: dict) -> None:
    sidecar = path.with_suffix(path.suffix + ".meta.json")
    with sidecar.open("w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2, sort_keys=True)


def _write_stock_basic(path: Path, rows: Iterable[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["symbol", "ts_code", "name", "market", "list_date"])
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _feature_csv_coverage(path: Path, date_field: str) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        with path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            dates = [row[date_field] for row in reader if row.get(date_field)]
    except (OSError, KeyError):
        return None
    if not dates:
        return None
    dates.sort()
    return {"rows": len(dates), "start_date": dates[0], "end_date": dates[-1]}


def _append_jsonl(path: Path, record: dict) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def _csv_coverage(path: Path) -> Optional[dict]:
    if not path.exists():
        return None
    try:
        with path.open("r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            dates = [row["date"] for row in reader if row.get("date")]
    except (OSError, KeyError):
        return None
    if not dates:
        return None
    dates.sort()
    return {"rows": len(dates), "start_date": dates[0], "end_date": dates[-1]}


def _covers_requested_range(existing: dict, start_date: str, end_date: str) -> bool:
    requested_start = _iso_date(start_date)
    requested_end = _iso_date(end_date)
    if existing["start_date"] > requested_start and _date_gap_days(requested_start, existing["start_date"]) > 7:
        return False
    if existing["end_date"] >= requested_end:
        return True
    return 0 <= _date_gap_days(existing["end_date"], requested_end) <= 7


def _date_gap_days(start: str, end: str) -> int:
    from datetime import date

    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _clean_rows(rows: List[dict]) -> List[dict]:
    clean = []
    for row in rows:
        try:
            clean.append(
                {
                    "date": row["date"],
                    "open": float(row["open"]),
                    "high": float(row["high"]),
                    "low": float(row["low"]),
                    "close": float(row["close"]),
                    "volume": float(row["volume"]),
                }
            )
        except (TypeError, ValueError, KeyError):
            continue
    return sorted(clean, key=lambda item: item["date"])


def _float_or_blank(value):
    if value in ("", None):
        return ""
    try:
        return float(value)
    except (TypeError, ValueError):
        return ""


def _records(df) -> List[dict]:
    if df is None:
        return []
    if hasattr(df, "to_dict"):
        return df.to_dict("records")
    return list(df)


def _column_values(df, names: List[str]) -> List[object]:
    for name in names:
        if hasattr(df, "__contains__") and name in df:
            return list(df[name])
    records = _records(df)
    for name in names:
        if records and name in records[0]:
            return [row[name] for row in records]
    return []


def _token(value: Optional[str]) -> str:
    token = value or get_config_value("TUSHARE_TOKEN")
    if not token:
        raise ValueError("TUSHARE_TOKEN is required for Tushare")
    return token


def _compact_date(value: str) -> str:
    return value.replace("-", "")


def _iso_date(value) -> str:
    text = str(value)
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text[:10]


def _timestamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _plain_symbol(symbol: str) -> str:
    text = str(symbol).strip()
    if text.startswith(("sh.", "sz.", "bj.")):
        return text.split(".", 1)[1]
    if "." in text:
        return text.split(".", 1)[0]
    if text.startswith(("sh", "sz", "bj")):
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


def _baostock_code(symbol: str) -> str:
    text = str(symbol).strip().lower()
    if text.startswith(("sh.", "sz.", "bj.")):
        return text
    plain = _plain_symbol(text)
    if plain.startswith(("6", "9")):
        return f"sh.{plain}"
    if plain.startswith(("0", "2", "3")):
        return f"sz.{plain}"
    if plain.startswith(("4", "8")):
        return f"bj.{plain}"
    return text


def _is_a_share_code(symbol: str) -> bool:
    plain = _plain_symbol(symbol)
    return len(plain) == 6 and plain[0] in {"0", "2", "3", "4", "6", "8", "9"}


def _import_akshare():
    try:
        import akshare as ak
    except ImportError as exc:
        raise ImportError("Install akshare first: python3 -m pip install akshare") from exc
    return ak


def _import_tushare():
    try:
        import tushare as ts
    except ImportError as exc:
        raise ImportError("Install tushare first: python3 -m pip install tushare") from exc
    return ts


def _import_baostock():
    try:
        import baostock as bs
    except ImportError as exc:
        raise ImportError("Install baostock first: python3 -m pip install baostock") from exc
    return bs


# ---------------------------------------------------------------------------
# 扩展字段抓取 — P0: daily_basic / adj_factor / stk_limit / daily_price_ext
# ---------------------------------------------------------------------------

# 特征输出根目录
_FEATURES_DIR = Path("data/features")

# 各特征的字段和输出配置
# mode: "by_date" — 按日期调用 API（一次获取当天全部股票），按股票分文件落库
# mode: "by_stock" — 按股票调用 API
_FEATURE_CONFIGS = {
    "daily_basic": {
        "api": "daily_basic",
        "mode": "by_date",
        "fields": [
            "ts_code", "trade_date", "close", "turnover_rate", "turnover_rate_f",
            "volume_ratio", "pe", "pe_ttm", "pb", "ps", "ps_ttm",
            "dv_ratio", "dv_ttm", "total_share", "float_share", "free_share",
            "total_mv", "circ_mv",
        ],
        "output_dir": _FEATURES_DIR / "daily_basic",
        "date_col": "trade_date",
        "date_param": "trade_date",
        "manifest_name": "fetch_manifest_daily_basic.jsonl",
        "sleep_seconds": 65.0,  # free tier: ~1次/分钟
    },
    "adj_factor": {
        "api": "adj_factor",
        "mode": "by_date",
        "fields": ["ts_code", "trade_date", "adj_factor"],
        "output_dir": _FEATURES_DIR / "adj_factor",
        "date_col": "trade_date",
        "date_param": "trade_date",
        "manifest_name": "fetch_manifest_adj_factor.jsonl",
        "sleep_seconds": 65.0,
    },
    "daily_price_ext": {
        "api": "daily",
        "mode": "by_date",
        "fields": ["ts_code", "trade_date", "pre_close", "change", "pct_chg", "amount"],
        "output_dir": _FEATURES_DIR / "daily_price_ext",
        "date_col": "trade_date",
        "date_param": "trade_date",
        "manifest_name": "fetch_manifest_daily_price_ext.jsonl",
        "sleep_seconds": 1.5,  # daily 接口限频较宽松，约 50次/分钟
    },
}


def _resolve_tushare_token(token: Optional[str] = None) -> str:
    return token or _token(None)


def _get_tushare_pro(token: Optional[str] = None):
    """获取 Tushare pro API 实例。"""
    ts = _import_tushare()
    return ts.pro_api(_token(token))


def _load_symbols_from_args(
    symbols: Optional[List[str]] = None,
    universe_path: Optional[Path] = None,
    limit: int = 0,
) -> List[dict]:
    """从参数加载目标股票列表，返回 [{'symbol': '000001', 'ts_code': '000001.SZ'}, ...]"""
    if symbols:
        return [{"symbol": _plain_symbol(s), "ts_code": _ts_code(s)} for s in symbols]

    path = universe_path or Path("data/universe_core.csv")
    if not path.exists():
        path = Path("data/universe.csv")
    if not path.exists():
        raise FileNotFoundError(
            "未指定 --symbols 且未找到 universe 文件 (data/universe_core.csv 或 data/universe.csv)"
        )

    stocks = []
    with path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sym = row.get("symbol", "") or row.get("ts_code", "")
            if not _is_a_share_code(sym):
                continue
            stocks.append({"symbol": _plain_symbol(sym), "ts_code": row.get("ts_code", _ts_code(sym))})

    if limit and limit > 0:
        stocks = stocks[:limit]
    return stocks


def _generate_trading_dates(start_date: str, end_date: str) -> List[str]:
    """生成区间内所有日期的列表 (YYYYMMDD 格式)。排除周末。"""
    from datetime import date, timedelta

    start = date.fromisoformat(_iso_date(start_date))
    end = date.fromisoformat(_iso_date(end_date))
    dates = []
    current = start
    while current <= end:
        if current.weekday() < 5:  # Mon-Fri
            dates.append(current.strftime("%Y%m%d"))
        current += timedelta(days=1)
    return dates


def _feature_date_coverage_check(output_dir: Path, date_str: str) -> bool:
    """检查某一天的数据是否已存在（通过检查一个样本文件来判断）。"""
    checkpoint = output_dir / ".date_checkpoint"
    if not checkpoint.exists():
        return False
    try:
        covered = set()
        with checkpoint.open("r") as f:
            for line in f:
                covered.add(line.strip())
        return date_str in covered
    except OSError:
        return False


def _mark_date_covered(output_dir: Path, date_str: str) -> None:
    """标记某一天已抓取完成。"""
    checkpoint = output_dir / ".date_checkpoint"
    with checkpoint.open("a") as f:
        f.write(date_str + "\n")


def _load_date_checkpoint(output_dir: Path) -> set:
    """加载已完成的日期集合。"""
    checkpoint = output_dir / ".date_checkpoint"
    if not checkpoint.exists():
        return set()
    covered = set()
    with checkpoint.open("r") as f:
        for line in f:
            line = line.strip()
            if line:
                covered.add(line)
    return covered


def _flush_buffers(
    odir: Path, buffers: Dict[str, List[dict]], fields: List[str],
    feature_name: str, force: bool = False,
) -> None:
    """将内存缓冲中的特征数据写入各股票 CSV 文件（增量合并）。"""
    for sym, new_rows in buffers.items():
        csv_path = odir / f"{sym}.csv"
        rows_sorted = sorted(new_rows, key=lambda r: str(r.get("trade_date", "")))

        existing_rows = []
        if csv_path.exists() and not force:
            existing_rows = _read_feature_csv(csv_path, fields)

        seen = {r["trade_date"] for r in existing_rows}
        merged = existing_rows + [r for r in rows_sorted if r["trade_date"] not in seen]
        merged.sort(key=lambda r: str(r.get("trade_date", "")))

        _write_feature_csv(csv_path, merged, fields)
        _write_feature_meta(csv_path, {
            "created_at": _timestamp(), "symbol": sym,
            "source": "tushare", "feature": feature_name,
            "rows": len(merged),
            "start_date": merged[0].get("trade_date", ""),
            "end_date": merged[-1].get("trade_date", ""),
        })


def fetch_feature_data(
    feature_name: str,
    output_dir: Optional[Path] = None,
    start_date: str = "20210621",
    end_date: str = "20260618",
    symbols: Optional[List[str]] = None,
    universe_path: Optional[Path] = None,
    limit: int = 0,
    sleep_seconds: Optional[float] = None,
    tushare_token: Optional[str] = None,
    force: bool = False,
    max_dates: int = 0,
    quiet: bool = False,
) -> dict:
    """
    通用特征数据抓取函数（按日期批量拉取模式）。

    按日期调用 Tushare API，一次获取当天全部股票数据，
    然后按股票分文件落库到 data/features/{feature}/{symbol}.csv。

    feature_name: 'daily_basic' | 'adj_factor' | 'daily_price_ext'
    """
    if feature_name not in _FEATURE_CONFIGS:
        raise ValueError(f"不支持的特征类型: {feature_name}，可选: {list(_FEATURE_CONFIGS.keys())}")

    cfg = _FEATURE_CONFIGS[feature_name]
    odir = output_dir or cfg["output_dir"]
    odir.mkdir(parents=True, exist_ok=True)

    manifest_path = Path("data") / cfg["manifest_name"]
    failures_path = odir / "fetch_failures.jsonl"

    token = _resolve_tushare_token(tushare_token)
    sleep = sleep_seconds if sleep_seconds is not None else cfg.get("sleep_seconds", 1.0)

    # 加载目标股票
    target_stocks = _load_symbols_from_args(symbols=symbols, universe_path=universe_path, limit=limit)
    target_ts_codes = {s["ts_code"] for s in target_stocks}
    target_syms = {s["symbol"] for s in target_stocks}
    filter_stocks = len(target_stocks) > 0

    # 生成要抓取的日期列表
    all_dates = _generate_trading_dates(start_date, end_date)
    covered = _load_date_checkpoint(odir) if not force else set()
    dates_to_fetch = [d for d in all_dates if d not in covered]
    if max_dates and max_dates > 0:
        dates_to_fetch = dates_to_fetch[:max_dates]

    n_dates = len(dates_to_fetch)
    if n_dates == 0:
        if not quiet:
            print("所有日期已覆盖，无需抓取", file=sys.stderr)
        return {
            "feature": feature_name, "mode": "by_date",
            "total_dates": len(all_dates), "covered_dates": len(covered),
            "dates_to_fetch": 0, "succeeded": 0, "failed": 0,
        }

    if not quiet:
        print(f"📅 {feature_name}: {len(covered)} 天已覆盖, 待抓取 {n_dates} 天, sleep={sleep}s", file=sys.stderr)

    pro = _get_tushare_pro(token)
    method = getattr(pro, cfg["api"])
    fields_str = ",".join(cfg["fields"])
    date_param = cfg.get("date_param", "trade_date")

    succeeded_dates = 0
    failed_dates = 0
    total_rows = 0
    per_stock_buffers: Dict[str, List[dict]] = {}  # symbol → accumulated rows
    _flush_interval = 50  # 每 N 个日期落库一次，防止内存丢失

    for i, trade_date in enumerate(dates_to_fetch):
        started_at = _timestamp()
        try:
            df = method(**{date_param: trade_date}, fields=fields_str)
            rows = []
            for row in _records(df):
                record = {}
                for f in cfg["fields"]:
                    val = row.get(f)
                    record[f] = val
                # 统一日期列名
                d_val = row.get("trade_date", trade_date)
                record["trade_date"] = _iso_date(d_val)
                rows.append(record)

            if not rows:
                if not quiet:
                    print(f"  [{i+1:4d}/{n_dates}] {_iso_date(trade_date)}: 0 行 (休市?)", file=sys.stderr)
                _mark_date_covered(odir, trade_date)
                succeeded_dates += 1
                continue

            # 分股票缓冲
            for row in rows:
                ts_code = str(row.get("ts_code", ""))
                plain = _plain_symbol(ts_code)
                if filter_stocks and plain not in target_syms:
                    continue  # 不在目标范围
                if plain not in per_stock_buffers:
                    per_stock_buffers[plain] = []
                per_stock_buffers[plain].append(row)

            total_rows += len(rows)
            _mark_date_covered(odir, trade_date)
            succeeded_dates += 1

            # 定期落库，防止内存数据丢失
            if (succeeded_dates) % _flush_interval == 0 and per_stock_buffers:
                _flush_buffers(odir, per_stock_buffers, cfg["fields"], feature_name, force)
                if not quiet:
                    print(f"  💾 [{i+1:4d}/{n_dates}] 已落库 {len(per_stock_buffers)} 只股票", file=sys.stderr)
                per_stock_buffers.clear()

            if not quiet and (i + 1) % 20 == 0:
                print(f"  [{i+1:4d}/{n_dates}] {_iso_date(trade_date)}: {len(rows)} 行, "
                      f"缓冲 {sum(len(v) for v in per_stock_buffers.values())} 行, "
                      f"{len(per_stock_buffers)} 只股票", file=sys.stderr)

        except Exception as exc:
            failed_dates += 1
            error_str = repr(exc)
            _append_jsonl(failures_path, {
                "created_at": started_at, "trade_date": _iso_date(trade_date),
                "status": "failed", "feature": feature_name, "error": error_str,
            })
            if not quiet:
                print(f"  [{i+1:4d}/{n_dates}] ❌ {_iso_date(trade_date)}: {error_str[:80]}", file=sys.stderr)

        time.sleep(sleep)

    # 最终落库：将所有缓冲数据写入各股票 CSV 文件
    if per_stock_buffers:
        _flush_buffers(odir, per_stock_buffers, cfg["fields"], feature_name, force)
    stocks_written = len(per_stock_buffers)

    # 写入 manifest 汇总
    _append_jsonl(manifest_path, {
        "created_at": _timestamp(),
        "status": "batch_complete",
        "feature": feature_name,
        "mode": "by_date",
        "dates_fetched": succeeded_dates,
        "dates_failed": failed_dates,
        "stocks_written": stocks_written,
        "total_rows_buffered": sum(len(v) for v in per_stock_buffers.values()),
    })

    result = {
        "feature": feature_name,
        "mode": "by_date",
        "total_dates": len(all_dates),
        "previously_covered": len(covered),
        "dates_to_fetch": n_dates,
        "dates_succeeded": succeeded_dates,
        "dates_failed": failed_dates,
        "stocks_written": stocks_written,
        "output_dir": str(odir),
        "manifest_path": str(manifest_path),
        "failures_path": str(failures_path),
    }
    if not quiet:
        print(f"\n✅ {feature_name}: {succeeded_dates}/{n_dates} 天完成, "
              f"{stocks_written} 只股票落库", file=sys.stderr)
    return result


def _read_feature_csv(path: Path, fields: List[str]) -> List[dict]:
    """读取已有特征 CSV 文件。"""
    rows = []
    with path.open("r", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append({k: row.get(k, "") for k in fields})
    return rows


def _read_feature_csv_any(path: Path) -> List[dict]:
    with path.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _read_rows_by_date(path: Path) -> Dict[str, dict]:
    if not path.exists():
        return {}
    with path.open("r", newline="", encoding="utf-8") as f:
        return {row.get("date", ""): row for row in csv.DictReader(f) if row.get("date")}


def _write_feature_csv(path: Path, rows: List[dict], fields: List[str]) -> None:
    """写入特征 CSV。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})


def _write_records_csv(path: Path, rows: List[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = []
    for row in rows:
        for field in row:
            if field not in fields:
                fields.append(field)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def _write_feature_meta(path: Path, record: dict) -> None:
    """写入特征 CSV 的 sidecar meta.json。"""
    sidecar = path.with_suffix(path.suffix + ".meta.json")
    with sidecar.open("w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2, sort_keys=True)


def _load_stock_basic_map(path: Path) -> Dict[str, dict]:
    if not path.exists():
        return {}
    with path.open("r", newline="", encoding="utf-8") as f:
        return {row.get("symbol", ""): row for row in csv.DictReader(f)}


def _limit_rate_for_symbol(symbol: str, trade_date: str, is_st: str, metadata: dict) -> tuple:
    if str(is_st).strip() == "1":
        return 0.05, "st_5pct"
    plain = _plain_symbol(symbol)
    ts_code = str(metadata.get("ts_code") or _ts_code(plain))
    if ts_code.endswith(".BJ") or plain.startswith(("4", "8")):
        return 0.30, "bj_30pct"
    if plain.startswith("300") or plain.startswith("301") or plain.startswith("688"):
        return 0.20, "growth_or_star_20pct"
    return 0.10, "main_board_10pct"


def _limit_price(preclose: float, rate: float, up: bool) -> str:
    multiplier = Decimal("1") + (Decimal(str(rate)) if up else -Decimal(str(rate)))
    price = Decimal(str(preclose)) * multiplier
    return str(price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _float_or_none(value):
    if value in ("", None):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
