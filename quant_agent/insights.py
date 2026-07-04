from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from .memory import ExperimentStore, read_jsonl
from .scoring import quality_score


def write_research_insights(experiment_dir: Path, output_path: Optional[Path] = None) -> Path:
    store = ExperimentStore(experiment_dir)
    rows = list(read_jsonl(store.results_path))
    if not rows:
        raise ValueError(f"No result records found in {store.results_path}")
    output_path = output_path or experiment_dir / "research_notes.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(_render_insights(rows), encoding="utf-8")
    return output_path


def _render_insights(rows: List[dict]) -> str:
    ranked = sorted(rows, key=lambda row: (row.get("annualized_return", -999), row.get("sharpe", -999)), reverse=True)
    quality_ranked = sorted(rows, key=quality_score, reverse=True)
    by_kind = _group_by_kind(rows)
    lines = [
        "# Research Notes",
        "",
        f"- Total experiments: {len(rows)}",
        f"- Best fingerprint: `{ranked[0].get('fingerprint')}`",
        f"- Best annualized return: {_pct(ranked[0].get('annualized_return'))}",
        f"- Best max drawdown: {_pct(ranked[0].get('max_drawdown'))}",
        f"- Best quality fingerprint: `{quality_ranked[0].get('fingerprint')}`",
        "",
        "## Strategy Family Summary",
        "",
        "| Kind | Count | Avg Annualized | Best Annualized | Avg Sharpe | Avg Max Drawdown | Avg Turnover | Avg Cash | Avg Quality |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for kind, stats in sorted(by_kind.items(), key=lambda item: item[1]["avg_quality"], reverse=True):
        lines.append(
            f"| {kind} | {stats['count']} | {_pct(stats['avg_annualized'])} | {_pct(stats['best_annualized'])} | {_num(stats['avg_sharpe'])} | {_pct(stats['avg_max_drawdown'])} | {_pct(stats['avg_turnover'])} | {_pct(stats['avg_cash'])} | {_num(stats['avg_quality'])} |"
        )
    lines.extend(["", "## Top Strategies", ""])
    lines.extend(
        [
            "| Rank | Fingerprint | Kind | Annualized | Excess | Max Drawdown | Sharpe | Turnover | Cash | Quality |",
            "| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for idx, row in enumerate(quality_ranked[:10], start=1):
        lines.append(
            f"| {idx} | `{row.get('fingerprint')}` | {row.get('kind')} | {_pct(row.get('annualized_return'))} | {_pct(row.get('excess_annualized_return'))} | {_pct(row.get('max_drawdown'))} | {_num(row.get('sharpe'))} | {_pct(row.get('average_turnover'))} | {_pct(row.get('average_cash_ratio'))} | {_num(quality_score(row))} |"
        )
    lines.extend(["", "## Weak Areas", ""])
    weak = [row for row in rows if row.get("annualized_return", 0) < 0 or row.get("max_drawdown", 0) < -0.35]
    if weak:
        weak_by_kind = _group_by_kind(weak)
        for kind, stats in sorted(weak_by_kind.items(), key=lambda item: item[1]["count"], reverse=True):
            lines.append(f"- {kind}: {stats['count']} weak experiments, avg annualized {_pct(stats['avg_annualized'])}.")
    else:
        lines.append("- No weak areas detected under the current thresholds.")
    lines.extend(["", "## Next Search Bias", ""])
    for kind, stats in sorted(by_kind.items(), key=lambda item: item[1]["avg_quality"], reverse=True)[:3]:
        lines.append(f"- Explore local mutations around `{kind}`; avg quality {_num(stats['avg_quality'])}, best annualized {_pct(stats['best_annualized'])}.")
    high_cash = [row for row in rows if float(row.get("average_cash_ratio") or 0.0) > 0.5]
    high_turnover = [row for row in rows if float(row.get("average_turnover") or 0.0) > 0.5]
    if high_cash:
        lines.append(f"- Penalize sparse-signal variants; {len(high_cash)} experiments kept more than 50% average cash.")
    if high_turnover:
        lines.append(f"- Penalize high-turnover variants; {len(high_turnover)} experiments averaged more than 50% turnover.")
    lines.append("- Keep a random exploration sleeve to avoid overfitting to early winners.")
    return "\n".join(lines) + "\n"


def _group_by_kind(rows: List[dict]) -> Dict[str, dict]:
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.get("kind", "unknown")].append(row)
    stats = {}
    for kind, items in grouped.items():
        annualized = [float(row.get("annualized_return", 0.0)) for row in items]
        sharpe = [float(row.get("sharpe", 0.0)) for row in items]
        drawdown = [float(row.get("max_drawdown", 0.0)) for row in items]
        turnover = [float(row.get("average_turnover") or 0.0) for row in items]
        cash = [float(row.get("average_cash_ratio") or 0.0) for row in items]
        quality = [quality_score(row) for row in items]
        stats[kind] = {
            "count": len(items),
            "avg_annualized": sum(annualized) / len(annualized),
            "best_annualized": max(annualized),
            "avg_sharpe": sum(sharpe) / len(sharpe),
            "avg_max_drawdown": sum(drawdown) / len(drawdown),
            "avg_turnover": sum(turnover) / len(turnover),
            "avg_cash": sum(cash) / len(cash),
            "avg_quality": sum(quality) / len(quality),
        }
    return stats


def _pct(value) -> str:
    if value is None:
        return ""
    return f"{float(value) * 100:.2f}%"


def _num(value) -> str:
    if value is None:
        return ""
    return f"{float(value):.3f}"
