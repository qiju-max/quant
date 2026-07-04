import json
from pathlib import Path
from typing import Any, Dict, Iterable, Set


class ExperimentStore:
    def __init__(self, root: Path):
        self.root = root
        self.backtest_dir = root / "backtests"
        self.state_path = root / "state.json"
        self.ideas_path = root / "ideas.jsonl"
        self.results_path = root / "results.jsonl"
        self.best_path = root / "best_strategies.jsonl"
        self.heartbeat_path = root / "heartbeat.json"
        self.supervisor_path = root / "supervisor_runs.jsonl"
        self.root.mkdir(parents=True, exist_ok=True)
        self.backtest_dir.mkdir(parents=True, exist_ok=True)

    def load_state(self) -> Dict[str, Any]:
        if not self.state_path.exists():
            return {"iteration": 0, "tried_fingerprints": []}
        with self.state_path.open("r", encoding="utf-8") as f:
            return json.load(f)

    def save_state(self, state: Dict[str, Any]) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)
        tmp.replace(self.state_path)

    def tried_fingerprints(self) -> Set[str]:
        state = self.load_state()
        return set(state.get("tried_fingerprints", []))

    def append_jsonl(self, path: Path, record: Dict[str, Any]) -> None:
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    def write_json(self, path: Path, record: Dict[str, Any]) -> None:
        tmp = path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2, sort_keys=True)
        tmp.replace(path)

    def write_heartbeat(self, record: Dict[str, Any]) -> None:
        self.write_json(self.heartbeat_path, record)

    def record_supervisor(self, record: Dict[str, Any]) -> None:
        self.append_jsonl(self.supervisor_path, record)

    def record_idea(self, record: Dict[str, Any]) -> None:
        self.append_jsonl(self.ideas_path, record)

    def record_result(self, record: Dict[str, Any]) -> None:
        self.append_jsonl(self.results_path, record)

    def record_best(self, record: Dict[str, Any]) -> None:
        self.append_jsonl(self.best_path, record)

    def save_backtest(self, fingerprint: str, record: Dict[str, Any]) -> Path:
        path = self.backtest_dir / f"{fingerprint}.json"
        with path.open("w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False, indent=2, sort_keys=True)
        return path


def read_jsonl(path: Path) -> Iterable[Dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
