"""Uruchamia cały MAS: 12 agentów, każdy jako osobny proces. Ctrl+C zatrzymuje wszystkich.

  python agents/run_mas.py                       # agenci kończą razem z symulatorem
  python agents/run_mas.py --keep-running        # czekają na kolejne przebiegi

Padnięcie agenta na żywo (z drugiego terminala, gdy pierwszy działa):
  python agents/run_mas.py --list                # kto żyje
  python agents/run_mas.py --stop coordinator    # zabija jeden proces, broker ogłasza jego śmierć
  python agents/run_mas.py --start coordinator   # uruchamia go znowu z tymi samymi opcjami

Numery procesów i opcje są w runs/mas_pids.json.
"""
import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

from run_agent import add_options

from mas import registry

ROOT = Path(__file__).resolve().parent.parent
AGENT_SCRIPT = Path(__file__).resolve().with_name("run_agent.py")
PID_FILE = ROOT / "runs" / "mas_pids.json"
STOP_TIMEOUT_S = 5


# --- procesy ---

def started_at(pid):
    """Chwila startu działającego procesu albo None, gdy go nie ma. System używa numerów PID ponownie,
    więc sam numer nie wystarcza: --stop mógłby zabić zupełnie inny program."""
    if os.name != "nt":
        out = subprocess.run(["ps", "-o", "stat=,lstart=", "-p", str(pid)], capture_output=True, text=True).stdout
        state, _, start = out.strip().partition(" ")
        return start.strip() if start and not state.startswith("Z") else None
    # Windows: os.kill(pid, 0) wysłałby Ctrl+C, a tasklist potrafi trwać kilkanaście sekund, więc pytamy system
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = wintypes.HANDLE(kernel32.OpenProcess(0x1000, False, pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    code, times = wintypes.DWORD(), [wintypes.FILETIME() for _ in range(4)]
    kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    kernel32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times))
    kernel32.CloseHandle(handle)
    if code.value != 259:  # 259: proces jeszcze działa
        return None
    return str((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime)


def kill(pid):
    """Nagłe zabicie, bez pożegnania: śmierć agenta ma ogłosić broker (testament MQTT)."""
    try:
        os.kill(pid, signal.SIGTERM if os.name == "nt" else signal.SIGKILL)
    except OSError:
        pass  # już nie działa


def spawn(agent_id, options):
    return subprocess.Popen([sys.executable, str(AGENT_SCRIPT), "--agent", agent_id, *options], cwd=ROOT)


# --- plik z numerami procesów ---

def read_state():
    try:
        state = json.loads(PID_FILE.read_text(encoding="utf-8"))
        return {"options": list(state["options"]), "pids": dict(state["pids"]), "started": dict(state["started"])}
    except (OSError, ValueError, KeyError, TypeError):
        return {"options": [], "pids": {}, "started": {}}


def write_state(options, pids):
    state = {"options": options, "pids": pids, "started": {a: started_at(pid) for a, pid in pids.items()}}
    PID_FILE.parent.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def alive_agents(state):
    return [agent_id for agent_id, pid in state["pids"].items()
            if state["started"].get(agent_id) and started_at(pid) == state["started"][agent_id]]


# --- polecenia ---

def check_broker(host, port):
    """Jeden czytelny błąd zamiast dwunastu takich samych od każdego agenta."""
    try:
        socket.create_connection((host, port), timeout=3).close()
    except OSError as e:
        sys.exit(f"Błąd: nie można połączyć z brokerem MQTT {host}:{port} ({e}). "
                 "Uruchom go poleceniem 'docker compose up -d'.")


def list_agents():
    state = read_state()
    alive = alive_agents(state)
    for agent_id in registry.AGENT_IDS:
        pid = state["pids"].get(agent_id)
        print(f"{agent_id:26} {'działa (PID ' + str(pid) + ')' if agent_id in alive else 'nie działa'}")


def stop_agent(agent_id):
    state = read_state()
    if agent_id not in alive_agents(state):
        sys.exit(f"{agent_id} nie działa")
    kill(state["pids"][agent_id])
    print(f"{agent_id}: proces {state['pids'][agent_id]} zatrzymany")


def start_agent(agent_id):
    state = read_state()
    if agent_id in alive_agents(state):
        sys.exit(f"{agent_id} już działa (PID {state['pids'][agent_id]})")
    proc = spawn(agent_id, state["options"])
    alive = {a: state["pids"][a] for a in alive_agents(state)}
    write_state(state["options"], {**alive, agent_id: proc.pid})
    print(f"{agent_id}: uruchomiony (PID {proc.pid}), opcje: {' '.join(state['options']) or 'domyślne'}")


def run_all(options):
    state = read_state()
    if alive_agents(state):  # drugi klient o tym samym id wyrzucałby pierwszego z brokera i odwrotnie
        sys.exit("Błąd: agenci już działają: " + ", ".join(alive_agents(state)) +
                 ". Zatrzymaj ich (Ctrl+C w ich terminalu albo --stop <agent>).")
    procs = {agent_id: spawn(agent_id, options) for agent_id in registry.AGENT_IDS}
    write_state(options, {a: p.pid for a, p in procs.items()})
    print(f"Uruchomiono {len(procs)} agentów. Ctrl+C zatrzymuje wszystkich.", flush=True)
    codes = {}
    try:
        while True:
            for agent_id, proc in procs.items():
                if agent_id not in codes and proc.poll() is not None:
                    codes[agent_id] = proc.returncode
                    print(f"{agent_id}: proces zakończony (kod {proc.returncode})", flush=True)
            # agent wznowiony przez --start nie jest naszym dzieckiem, dlatego na końcu patrzymy też do pliku
            if len(codes) == len(procs) and not alive_agents(read_state()):
                return max(codes.values(), key=abs)
            time.sleep(0.5)
    except KeyboardInterrupt:
        return 0
    finally:
        stop_all(procs)


def stop_all(procs):
    """Ctrl+C dociera też do agentów, więc najpierw dajemy im chwilę, żeby sami się pożegnali."""
    deadline = time.time() + STOP_TIMEOUT_S
    while time.time() < deadline and any(p.poll() is None for p in procs.values()):
        time.sleep(0.1)
    state = read_state()
    for agent_id in alive_agents(state):
        kill(state["pids"][agent_id])


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Cały MAS: każdy agent jako osobny proces")
    one = ap.add_mutually_exclusive_group()
    one.add_argument("--list", action="store_true", help="pokazuje, którzy agenci działają")
    one.add_argument("--stop", choices=registry.AGENT_IDS, metavar="AGENT", help="zabija proces jednego agenta")
    one.add_argument("--start", choices=registry.AGENT_IDS, metavar="AGENT", help="uruchamia jednego agenta znowu")
    add_options(ap)
    return ap.parse_args(argv)


def agent_options(args):
    options = ["--broker", args.broker, "--port", str(args.port), "--config", str(Path(args.config).resolve())]
    return options + (["--keep-running"] if args.keep_running else [])


def main(argv=None):
    args = parse_args(argv)
    if args.list:
        list_agents()
    elif args.stop:
        stop_agent(args.stop)
    elif args.start:
        start_agent(args.start)
    else:
        check_broker(args.broker, args.port)
        sys.exit(run_all(agent_options(args)))


if __name__ == "__main__":
    main()
