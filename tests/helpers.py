import json
from pathlib import Path

import sim

ROOT = Path(__file__).resolve().parent.parent


def run_offline(tmp_path, run_id, *extra):
    """Uruchamia pełny przebieg offline i zwraca listę zdarzeń z logu."""
    sim.main(["--offline", "--config", str(ROOT / "config/sim.json"),
              "--runs-dir", str(tmp_path), "--run-id", run_id, *extra])
    lines = (tmp_path / run_id / "events.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]
