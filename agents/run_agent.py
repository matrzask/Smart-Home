"""Uruchamia jednego agenta MAS jako osobny proces (klient MQTT).

  python agents/run_agent.py --agent coordinator
  python agents/run_agent.py --agent room_agent_salon --keep-running   # kilka przebiegów po kolei

Wszystkich naraz uruchamia agents/run_mas.py. Lista identyfikatorów: mas/registry.py.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # żeby działało „from mas import ...”

from mas import registry, runner  # noqa: E402


def add_options(ap):
    """Opcje wspólne z run_mas.py, który przekazuje je dalej każdemu agentowi."""
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--config", default=str(registry.DEFAULT_CONFIG))
    ap.add_argument("--keep-running", action="store_true",
                    help="nie kończyć po przebiegu, tylko czekać na następny (seria seedów)")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Jeden agent MAS")
    ap.add_argument("--agent", required=True, choices=registry.AGENT_IDS, metavar="ID",
                    help=", ".join(registry.AGENT_IDS))
    add_options(ap)
    args = ap.parse_args(argv)
    agent = registry.make_agent(args.agent, registry.load_config(args.config))
    runner.run(agent, args.broker, args.port, args.keep_running)


if __name__ == "__main__":
    main()
