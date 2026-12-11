"""Uruchamia agenta regułowego w każdym pokoju z termostatem: każdy jako osobny proces.

Pozostałe opcje (np. --keep-running, --broker, --period) trafiają do każdego agenta. Agenci kończą pracę
razem z symulatorem (or/control: stop), a z --keep-running czekają na kolejny przebieg.
Ctrl+C zatrzymuje wszystkich.

  python agents/run_rule_agents.py
  python agents/run_rule_agents.py --keep-running
"""
import subprocess
import sys
from pathlib import Path

from rule_agent import ROOMS

AGENT = Path(__file__).resolve().with_name("rule_agent.py")


def main(argv=None):
    extra = sys.argv[1:] if argv is None else argv
    procs = [subprocess.Popen([sys.executable, str(AGENT), "--room", room, *extra]) for room in ROOMS]
    try:
        codes = [p.wait() for p in procs]
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()
        codes = [p.wait() for p in procs]
    sys.exit(max(codes))


if __name__ == "__main__":
    main()
