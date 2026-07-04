import csv
import json
from pathlib import Path
from typing import Dict, List, Optional


def audit_data_store(
    data_dir: Path = Path("data/daily"),
    benchmark_dir: Path = Path("data/benchmarks"),
    manifest_path: Path = Path("data/fetch_manifest.jsonl"),
    failures_path: Path = Path("data/fetch_failures.jsonl"),
    stock_basic_path: Path = Path("data/stock_basic.csv"),
    universe_path: Path = Path("data/universe.csv"),
    delisted_dir: Optional[Path] = Path("data/delisted"),
) -> Dict[str, object]:
    daily = _audit_csv_dir(data_dir)
    benchmarks = _audit_csv_dir(benchmark_dir)
    manifest = _audit_jsonl_status(manifest_path)
    failures = _read_jsonl_tail(failures_path, limit=10)
    result = {
        "daily": daily,
        "benchmarks": benchmarks,
        "manifest": manifest,
        "recent_failures": failures,
        "stock_basic": _csv_count(stock_basic_path),
        "universe": _csv_count(universe_path),
    }

    # Audit delisted stock data if present
    if delisted_dir and delisted_dir.exists():
        delisted = {}
        for subdir_name in ["adjusted", "ext", "financial", "limits", "enriched"]:
            subdir = delisted_dir / subdir_name / "daily_qfq" if subdir_name == "adjusted" else (
                delisted_dir / "enriched" / "daily_qfq_ext" if subdir_name == "enriched"
                else delisted_dir / subdir_name
            )
            if subdir.exists():
                delisted[subdir_name] = _audit_csv_dir(subdir)
            else:
                delisted[subdir_name] = {"path": str(subdir), "csv_count": 0, "exists": False}
        # Also check delisted metadata
        meta_path = delisted_dir / "delisted_stock_basic.csv"
        delisted["metadata"] = _csv_count(meta_path) if meta_path.exists() else {"path": str(meta_path), "exists": False, "rows": 0}
        # Check universe with delisted
        combined_path = Path("data/universe_with_delisted.csv")
        delisted["combined_universe"] = _csv_count(combined_path)
        result["delisted"] = delisted

    return result


def _audit_csv_dir(path: Path) -> Dict[str, object]:
    csv_paths = sorted(path.glob("*.csv")) if path.exists() else []
    meta_paths = sorted(path.glob("*.csv.meta.json")) if path.exists() else []
    meta_symbols = {meta.name.split(".csv.meta.json", 1)[0] for meta in meta_paths}
    missing_meta = [csv_path.stem for csv_path in csv_paths if csv_path.stem not in meta_symbols]
    ranges = []
    row_counts = []
    for csv_path in csv_paths:
        coverage = _csv_coverage(csv_path)
        if coverage:
            ranges.append(coverage)
            row_counts.append(coverage["rows"])
    return {
        "path": str(path),
        "csv_count": len(csv_paths),
        "meta_count": len(meta_paths),
        "missing_meta_count": len(missing_meta),
        "missing_meta_sample": missing_meta[:20],
        "min_start_date": min((item["start_date"] for item in ranges), default=None),
        "max_end_date": max((item["end_date"] for item in ranges), default=None),
        "min_rows": min(row_counts, default=0),
        "max_rows": max(row_counts, default=0),
        "avg_rows": round(sum(row_counts) / len(row_counts), 2) if row_counts else 0,
    }


def _audit_jsonl_status(path: Path) -> Dict[str, object]:
    rows = _read_jsonl(path)
    status_counts: Dict[str, int] = {}
    sources: Dict[str, int] = {}
    for row in rows:
        status = row.get("status", "unknown")
        status_counts[status] = status_counts.get(status, 0) + 1
        source = row.get("source")
        if source:
            sources[source] = sources.get(source, 0) + 1
    return {
        "path": str(path),
        "records": len(rows),
        "status_counts": status_counts,
        "sources": sources,
        "last_record": rows[-1] if rows else None,
    }


def _csv_count(path: Path) -> Dict[str, object]:
    if not path.exists():
        return {"path": str(path), "exists": False, "rows": 0}
    with path.open("r", newline="", encoding="utf-8") as f:
        rows = sum(1 for _ in csv.DictReader(f))
    return {"path": str(path), "exists": True, "rows": rows}


def _csv_coverage(path: Path) -> Optional[Dict[str, object]]:
    try:
        with path.open("r", newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    except OSError:
        return None
    dates = [row["date"] for row in rows if row.get("date")]
    if not dates:
        return None
    dates.sort()
    return {"path": str(path), "rows": len(dates), "start_date": dates[0], "end_date": dates[-1]}


def _read_jsonl(path: Path) -> List[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                rows.append({"status": "invalid_json", "raw": line.strip()[:200]})
    return rows


def _read_jsonl_tail(path: Path, limit: int) -> List[dict]:
    rows = _read_jsonl(path)
    return rows[-limit:]
