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


def load_cfg():
    import config
    return config.load(ROOT / "config/sim.json")


def make_world(cfg=None, start_time=None):
    """Świat z domyślnej konfiguracji. Wywoływać z katalogu projektu (monkeypatch.chdir(ROOT))."""
    from clock import Clock
    from world.house import World
    cfg = cfg or load_cfg()
    clock = Clock(start_time or cfg["scenario"]["start_time"], cfg["sim"]["minutes_per_tick"])
    return World(cfg, clock), cfg
