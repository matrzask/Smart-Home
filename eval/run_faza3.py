"""Pełna ewaluacja fazy 3 jedną komendą: scenariusze × seedy × warianty.

  python eval/run_faza3.py                                   # wszystko, wynik w eval/results/faza3
  python eval/run_faza3.py --scenarios s2_komendy_potoczne --seeds 1 2 --variants mas
  python eval/run_faza3.py --kill coordinator@120 --variants mas --scenarios s3_konflikt_priorytetow
  python eval/run_faza3.py --transport mqtt --seeds 1 --scenarios wieczor_filmowy   # żywy broker i procesy

Warianty działają na identycznych światach (ten sam scenariusz i seed):
  bez_agentow  sam dom i mieszkańcy, punkt odniesienia,
  agent_f2     agent regułowy z fazy 2 (agents/rule_agent.py, tylko ogrzewanie),
  mas          pełny klasyczny MAS (agents/mas).

Domyślnie (--transport local) agenci działają w tym samym procesie co symulator, połączeni szyną w pamięci.
Kod agentów i treść wiadomości są takie same jak przez MQTT, a przebieg nie czeka w czasie rzeczywistym
i jest powtarzalny. --transport mqtt uruchamia osobne procesy agentów i sim.py przez broker.

Wynik: runs.csv, summary.json, summary.md, agents.json, sim.json i run_info.json (seedy, wersja z gita).
Surowe logi zostają w runs/faza3 (poza repozytorium). Zmieniona seria (inne seedy, scenariusze, --kill, ...)
bez --out idzie do runs/faza3_proba, żeby przypadkiem nie nadpisać wyników pełnej ewaluacji.
"""
import argparse
import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for folder in ("eval", "agents", "simulator"):
    if str(ROOT / folder) not in sys.path:
        sys.path.insert(0, str(ROOT / folder))

import rule_agent  # noqa: E402
import sim  # noqa: E402
import summarize  # noqa: E402

SCENARIOS = ["s1_dzien_roboczy", "s2_komendy_potoczne", "s3_konflikt_priorytetow", "s4_zaklocenia",
             "wieczor_filmowy", "awaria_czujnika"]
SEEDS = [1, 2, 3, 4, 5]
VARIANTS = ["bez_agentow", "agent_f2", "mas"]
START_TIMEOUT_S = 60     # tyle czekamy na start procesów agentów (--transport mqtt)

COST_CHANGE = "cost_change_pct"  # tylko w kolumnach Δ: zmiana kosztu względem wariantu odniesienia [%]
# wiersze tabel w summary.md: (metryka, opis). Numer wiersza (od 1) to numer metryki z README.md (sekcja Metryki),
# więc zmiana kolejności albo nowa metryka wymaga też zmiany tabeli w README.
TABLE = [
    # komendy
    ("command_accuracy_pct", "trafność komend [%]"),
    ("accuracy_prosta_pct", "– komendy proste [%]"),
    ("accuracy_naturalna_pct", "– komendy naturalne [%]"),
    ("accuracy_potoczna_pct", "– komendy potoczne [%]"),
    ("commands_already_ok", "komendy spełnione już w chwili wypowiedzenia"),
    ("reaction_ticks", "czas reakcji [kroki]"),
    ("reaction_s", "czas reakcji [s]"),
    # energia i koszt
    ("energy_kwh", "energia [kWh]"),
    ("cost_pln", "koszt energii [PLN]"),
    ("cost_pln_day", "koszt energii na dobę [PLN]"),
    (COST_CHANGE, "zmiana kosztu [%]"),
    # komfort
    ("discomfort_min", "dyskomfort [minuty-osoby]"),
    ("discomfort_pct", "dyskomfort [% czasu w pokojach]"),
    # akcje agentów
    ("unwanted_actions", "niepożądane akcje"),
    ("actions", "akcje agentów"),
    ("rejected", "odrzucone akcje"),
    ("rejected_pct", "odrzucone akcje [%]"),
    ("ineffective_actions", "akcje bez skutku (zablokowane urządzenie)"),
    ("latency_ticks_mean", "opóźnienie akcji [kroki]"),
    # zakłócenia i współpraca agentów
    ("faults", "awarie"),
    ("agent_messages", "wiadomości agent-agent"),
    ("conflicts", "konflikty priorytetów"),
    ("conflicts_ok_pct", "konflikty rozstrzygnięte zgodnie z priorytetem [%]"),
    ("agent_failures", "padnięcia agentów"),
]
# te wiersze pomijamy w scenariuszu, w którym u wszystkich wyszły same zera (numery pozostałych się nie zmieniają)
HIDE_IF_ZERO = {"commands_already_ok", "ineffective_actions", "faults", "agent_messages", "conflicts", "agent_failures"}


# ---------------------------------------------------------------------------- szyna dla wariantu agent_f2

class RuleAgentBus:
    """Podłącza RuleAgent z fazy 2 do symulatora bez MQTT: ten sam podział tematów co w rule_agent.main()."""

    def __init__(self, inbox, cfg):
        self.inbox = inbox
        self.agents = [rule_agent.RuleAgent(room, cfg["rule_agent"], cfg["decision_period_ticks"])
                       for room in rule_agent.ROOMS]

    def publish(self, topic, payload, qos=0):
        payload = json.loads(json.dumps(payload))  # przez JSON, jak w MQTT
        for agent in self.agents:
            if topic == "or/control" and payload.get("event") == "start":
                agent.reset()
            elif topic == "or/clock":
                action = agent.on_clock(payload["tick"])
                if action:
                    self.inbox.add(f"or/actuators/{agent.actuator_id}/set",
                                   json.dumps(action, ensure_ascii=False).encode())
            elif topic == f"or/actuators/{agent.actuator_id}/ack":
                agent.on_ack(payload)
            elif topic.startswith("or/sensors/"):
                agent.on_sensor(topic.split("/")[-1], payload)

    def close(self):
        pass


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def make_transport(variant, agents_config, kills):
    """Funkcja (inbox, run_id) -> szyna, dla sim.run. None: przebieg bez agentów."""
    if variant == "bez_agentow":
        return None
    if variant == "agent_f2":
        return lambda inbox, run_id: RuleAgentBus(inbox, load_json(agents_config))
    from mas import registry
    from mas.local_bus import LocalBus
    cfg = registry.load_config(agents_config)
    return lambda inbox, run_id: LocalBus([registry.make_agent(a, cfg) for a in registry.AGENT_IDS], inbox, kills)


# ---------------------------------------------------------------------------- jeden przebieg

def run_id_of(job):
    return f"{Path(job['scenario']).stem}_{job['variant']}_s{job['seed']}"


def sim_argv(job):
    argv = ["--config", job["config"], "--scenario", job["scenario"], "--seed", str(job["seed"]),
            "--run-id", run_id_of(job), "--runs-dir", job["runs_dir"]]
    if job["transport"] == "mqtt":
        argv += ["--tick-real-seconds", str(job["tick_s"]), "--broker", job["broker"], "--port", str(job["port"])]
    return argv


def run_job(job):
    """Przebieg + metryki. Osobna funkcja na poziomie modułu, żeby dało się ją uruchomić w innym procesie."""
    os.chdir(ROOT)  # configi wskazują pliki względem katalogu projektu
    try:
        if job["transport"] == "mqtt":
            run_dir = run_mqtt(job)
        else:
            transport = make_transport(job["variant"], job["agents_config"], job["kills"])
            run_dir = sim.run(sim.parse_args(sim_argv(job) + ["--offline"]), transport=transport)
    except Exception:
        print(f"Błąd w przebiegu {run_id_of(job)}", file=sys.stderr, flush=True)
        raise
    row = summarize.metrics(summarize.read_events(summarize.find_log(run_dir)))
    row["variant"] = job["variant"]
    return row


# ---------------------------------------------------------------------------- przebieg przez broker

def agent_commands(job):
    """{agent_id: polecenie} procesów agentów."""
    common = ["--config", job["agents_config"], "--broker", job["broker"], "--port", str(job["port"])]
    if job["variant"] == "agent_f2":
        return {f"rule_agent_{room}": ["agents/rule_agent.py", "--room", room, *common] for room in rule_agent.ROOMS}
    if job["variant"] == "mas":
        from mas import registry
        return {a: ["agents/run_agent.py", "--agent", a, *common] for a in registry.AGENT_IDS}
    return {}


def last_tick(log_path):
    """Numer ostatniego kroku w logu, który symulator właśnie zapisuje (-1, gdy jeszcze nie ruszył)."""
    if not log_path.exists():
        return -1
    with open(log_path, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - 20000))
        lines = f.read().split(b"\n")[:-1]  # ostatni kawałek może być niedopisaną linią
    for line in reversed(lines):
        try:
            return json.loads(line)["tick"]
        except (ValueError, KeyError):
            continue
    return -1


def run_mqtt(job):
    """Prawdziwe procesy: najpierw agenci, potem sim.py. Zatrzymujemy tylko procesy, które sami uruchomiliśmy."""
    run_dir = Path(job["runs_dir"]) / run_id_of(job)
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "events.jsonl"
    log_path.unlink(missing_ok=True)  # stary log myliłby last_tick
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    kills, procs, outputs = dict(job["kills"]), {}, {}
    simulator = None
    try:
        for agent_id, argv in agent_commands(job).items():
            outputs[agent_id] = run_dir / f"{agent_id}.txt"
            with open(outputs[agent_id], "w", encoding="utf-8") as out:
                procs[agent_id] = subprocess.Popen([sys.executable, *argv], stdout=out, stderr=subprocess.STDOUT,
                                                   env=env)
        wait_for_agents(procs, outputs)
        simulator = subprocess.Popen([sys.executable, "simulator/sim.py", *sim_argv(job)], env=env)
        while simulator.poll() is None:
            for agent_id in [a for a, tick in kills.items() if last_tick(log_path) >= tick]:
                del kills[agent_id]
                procs[agent_id].kill()  # bez pożegnania, więc broker publikuje testament agenta
            time.sleep(0.1)
        if simulator.returncode:
            raise RuntimeError(f"{run_id_of(job)}: sim.py zakończył się błędem {simulator.returncode}")
    finally:
        # po or/control: stop agenci kończą sami; kto nie zdążył, tego zatrzymujemy
        deadline = time.time() + (10 if simulator and simulator.returncode == 0 else 0)
        for proc in [simulator, *procs.values()]:
            if proc is None:
                continue
            try:
                proc.wait(timeout=max(0, deadline - time.time()))
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    return run_dir


def wait_for_agents(procs, outputs):
    """Czeka, aż każdy agent wypisze „działa” (robi to po połączeniu z brokerem)."""
    deadline = time.time() + START_TIMEOUT_S
    waiting = set(procs)
    while waiting:
        for agent_id in sorted(waiting):
            text = outputs[agent_id].read_text(encoding="utf-8", errors="replace")
            if "działa" in text:
                waiting.discard(agent_id)
            elif procs[agent_id].poll() is not None or time.time() > deadline:
                raise RuntimeError(f"agent {agent_id} nie wystartował: {text.strip()[-500:]}")
        time.sleep(0.1)
    time.sleep(0.5)  # subskrypcje idą do brokera tuż po połączeniu


# ---------------------------------------------------------------------------- podsumowanie

def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0, "mean": None, "sd": None, "min": None, "max": None}
    return {"n": len(values), "mean": statistics.mean(values),
            "sd": statistics.stdev(values) if len(values) > 1 else None, "min": min(values), "max": max(values)}


def aggregate(rows, scenarios, variants, baseline):
    """{scenariusz: {wariant: {"stats": {metryka: ...}, "vs_baseline": {metryka: ...}}}}.

    vs_baseline to statystyka różnic liczonych parami (ten sam seed), więc nie miesza się do niej
    rozrzut samych światów między seedami.
    """
    by_key = {(r["scenario"], r["variant"], r["seed"]): r for r in rows}
    seeds = sorted({r["seed"] for r in rows})
    out = {}
    for scen in scenarios:
        out[scen] = {}
        for variant in variants:
            own = [by_key[scen, variant, s] for s in seeds]
            entry = {"stats": {k: stats([r[k] for r in own]) for k in summarize.NUMERIC}}
            if variant != baseline:
                base = [by_key[scen, baseline, s] for s in seeds]
                entry["vs_baseline"] = {
                    k: stats([r[k] - b[k] for r, b in zip(own, base) if r[k] is not None and b[k] is not None])
                    for k in summarize.NUMERIC}
                # dodatnie = wzrost kosztu
                entry["vs_baseline"][COST_CHANGE] = stats(
                    [100.0 * (r["cost_pln"] - b["cost_pln"]) / b["cost_pln"] for r, b in zip(own, base)])
            out[scen][variant] = entry
    return out


def command_table(rows, scen, variants):
    """Trafność każdej komendy osobno: w ilu seedach wykonana."""
    lines = []
    first = next(r for r in rows if r["scenario"] == scen)
    for i, cmd in enumerate(first["details"]["commands"]):
        cells = []
        for variant in variants:
            got = [r["details"]["commands"][i] for r in rows if r["scenario"] == scen and r["variant"] == variant]
            already = sum(c["already_ok"] for c in got)
            cells.append(f"{sum(c['ok'] for c in got)}/{len(got)}" + (f" ({already})" if already else ""))
        lines.append(f"| {cmd['tick']} | {cmd['room']} | {cmd['text']} | {cmd['level'] or '–'} | "
                     + " | ".join(cells) + " |")
    if not lines:
        return []
    return ["", "Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).", "",
            "| krok | pokój | komenda | poziom | " + " | ".join(variants) + " |",
            "|" + "---|" * (4 + len(variants)), *lines]


def fmt_stats(s, sign=False):
    if not s["n"]:
        return "–"
    f = "{:+.2f}" if sign else "{:.2f}"
    text = f.format(s["mean"]) + (f" ± {s['sd']:.2f}" if s["sd"] is not None else "")
    return text if sign or s["n"] < 2 else f"{text} ({s['min']:.2f}–{s['max']:.2f})"


def markdown(rows, agg, info):
    variants, baseline = info["variants"], info["baseline"]
    others = [v for v in variants if v != baseline]
    lines = ["# Ewaluacja fazy 3", "",
             f"Warianty: {', '.join(variants)}. Seedy: {', '.join(map(str, info['seeds']))}. "
             f"Wersja: {info['git']['commit'] or 'nieznana'}{' + niezapisane zmiany' if info['git']['dirty'] else ''}.", "",
             "W komórkach: średnia ± odchylenie standardowe (min–max) po seedach."
             + (f" Δ to różnica względem wariantu {baseline} liczona parami na tych samych seedach." if others else "")
             + " Nr to numer metryki z README.md (sekcja Metryki); brakujący numer to wiersz pominięty, bo w scenariuszu"
             " nie ma dla niego danych albo wszystkie warianty mają same zera.",
             ""]
    if info["kills"]:
        lines += ["Zatrzymane procesy: " + ", ".join(f"{a} w kroku {t}" for a, t in info["kills"].items())
                  + " (tylko w wariancie, który ma tego agenta).", ""]
    for scen, per_variant in agg.items():
        lines += [f"## {scen}", "",
                  "| nr | metryka | " + " | ".join(variants + [f"Δ {v}" for v in others]) + " |",
                  "|" + "---|" * (2 + len(variants) + len(others))]
        for nr, (key, label) in enumerate(TABLE, 1):
            if key == COST_CHANGE:  # istnieje tylko jako różnica względem wariantu odniesienia
                if others:
                    cells = [fmt_stats(per_variant[v]["vs_baseline"][key], sign=True) for v in others]
                    lines.append(f"| {nr} | {label} | " + " | ".join([""] * len(variants) + cells) + " |")
                continue
            found = [per_variant[v]["stats"][key] for v in variants]
            if not any(s["n"] for s in found) or (key in HIDE_IF_ZERO and not any(s["max"] for s in found)):
                continue
            cells = [fmt_stats(per_variant[v]["stats"][key]) for v in variants]
            cells += [fmt_stats(per_variant[v]["vs_baseline"][key], sign=True) for v in others]
            lines.append(f"| {nr} | {label} | " + " | ".join(cells) + " |")
        lines += command_table(rows, scen, variants) + [""]
    return "\n".join(lines)


def git_version():
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None
    status = git("status", "--porcelain", "--untracked-files=no")
    return {"commit": git("rev-parse", "HEAD"), "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "dirty": bool(status) if status is not None else None}


def save(out, rows, agg, info, args):
    out.mkdir(parents=True, exist_ok=True)
    keys = ["scenario", "variant", "seed", "run_id", "ticks", "commands"] + summarize.NUMERIC
    with open(out / "runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(keys + ["rejected_by_reason", "faults_by_source"])
        for r in rows:
            w.writerow([r[k] for k in keys] + [json.dumps(r["rejected_by_reason"]), json.dumps(r["faults_by_source"])])

    def dump(name, data):
        (out / name).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    dump("summary.json", {"baseline": info["baseline"], "aggregate": agg, "runs": rows})
    dump("run_info.json", info)
    (out / "summary.md").write_text(markdown(rows, agg, info), encoding="utf-8")
    shutil.copyfile(args.agents_config, out / "agents.json")
    shutil.copyfile(args.config, out / "sim.json")


# ---------------------------------------------------------------------------- wiersz poleceń

def scenario_path(name):
    """Nazwa z katalogu scenarios/ albo ścieżka do pliku."""
    path = Path(name)
    return path.resolve() if path.suffix == ".json" else ROOT / "scenarios" / f"{name}.json"


def parse_kill(text):
    agent_id, sep, tick = text.partition("@")
    if not agent_id or not sep or not tick.isdigit():
        raise argparse.ArgumentTypeError(f"'{text}': oczekiwano <agent_id>@<krok>, np. coordinator@120")
    return agent_id, int(tick)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Ewaluacja fazy 3: scenariusze × seedy × warianty.")
    ap.add_argument("--scenarios", nargs="+", default=SCENARIOS, help="nazwy z scenarios/ albo ścieżki do plików")
    ap.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    ap.add_argument("--variants", nargs="+", choices=VARIANTS, default=VARIANTS)
    ap.add_argument("--out", help="katalog wyników")
    ap.add_argument("--runs-dir", default=str(ROOT / "runs" / "faza3"), help="katalog na surowe logi")
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2), help="ile przebiegów naraz")
    ap.add_argument("--kill", nargs="+", type=parse_kill, default=[], metavar="AGENT@KROK",
                    help="zatrzymaj agenta w podanym kroku")
    ap.add_argument("--config", default=str(ROOT / "config" / "sim.json"))
    ap.add_argument("--agents-config", default=str(ROOT / "config" / "agents.json"))
    ap.add_argument("--transport", choices=["local", "mqtt"], default="local")
    ap.add_argument("--tick-real-seconds", type=float, default=0.5, help="tempo przy --transport mqtt")
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    args = ap.parse_args(argv)

    args.scenarios = [scenario_path(s) for s in args.scenarios]
    for path in args.scenarios:
        if not path.exists():
            ap.error(f"brak scenariusza {path}")
    args.kill = dict(args.kill)
    if args.kill:
        known = {a for v in args.variants for a in variant_agents(v)}
        for agent_id in args.kill:
            if agent_id not in known:
                ap.error(f"--kill: żaden z wybranych wariantów nie ma agenta '{agent_id}'")
        if "mas" not in args.variants and args.transport == "local":
            ap.error("--kill przy --transport local działa tylko w wariancie mas")
    # powtórzone wartości dałyby dwa przebiegi piszące do tego samego katalogu
    args.seeds, args.variants = list(dict.fromkeys(args.seeds)), list(dict.fromkeys(args.variants))
    args.scenarios = list(dict.fromkeys(args.scenarios))
    for name in ("config", "agents_config", "runs_dir"):
        setattr(args, name, str(Path(getattr(args, name)).resolve()))
    full = parse_defaults_match(ap, args)
    args.out = Path(args.out).resolve() if args.out else \
        ROOT / ("eval/results/faza3" if full else "runs/faza3_proba")
    if args.transport == "mqtt":
        args.jobs = 1  # wszyscy rozmawiają przez te same tematy, więc jeden przebieg naraz
    return args


def parse_defaults_match(ap, args):
    """Czy to pełna seria z domyślnymi ustawieniami (tylko taka może trafić do eval/results/faza3 bez --out)."""
    return (args.scenarios == [scenario_path(s) for s in SCENARIOS] and args.seeds == SEEDS
            and args.variants == VARIANTS and not args.kill and args.transport == "local"
            and all(Path(getattr(args, name)) == Path(ap.get_default(name)) for name in ("config", "agents_config")))


def variant_agents(variant):
    if variant == "agent_f2":
        return [f"rule_agent_{room}" for room in rule_agent.ROOMS]
    if variant == "mas":
        from mas import registry
        return list(registry.AGENT_IDS)
    return []


def run_all(jobs, workers):
    """Wyniki w kolejności zadań, niezależnie od tego, który proces skończył pierwszy."""
    rows = [None] * len(jobs)

    def done(i, row, count):
        rows[i] = row
        print(f"[{count}/{len(jobs)}] {run_id_of(jobs[i])}: trafność {summarize.fmt(row['command_accuracy_pct'])}%, "
              f"koszt {row['cost_pln']:.2f} PLN, dyskomfort {row['discomfort_min']} min", flush=True)

    if workers <= 1:
        for i, job in enumerate(jobs):
            done(i, run_job(job), i + 1)
        return rows
    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(run_job, job): i for i, job in enumerate(jobs)}
        try:
            for count, future in enumerate(as_completed(futures), 1):
                done(futures[future], future.result(), count)
        except BaseException:
            pool.shutdown(cancel_futures=True)  # jeden zepsuty przebieg psuje tabelę, więc nie liczymy reszty
            raise
    return rows


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows: wyjście do pliku ma domyślnie kodowanie bez polskich liter
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    args = parse_args(argv)
    start = time.time()
    jobs = []
    for scenario in args.scenarios:
        for variant in args.variants:
            agents = variant_agents(variant)
            kills = {a: t for a, t in args.kill.items() if a in agents}
            for seed in args.seeds:
                jobs.append({"scenario": str(scenario), "variant": variant, "seed": seed, "kills": kills,
                             "config": args.config, "agents_config": args.agents_config, "runs_dir": args.runs_dir,
                             "transport": args.transport, "tick_s": args.tick_real_seconds,
                             "broker": args.broker, "port": args.port})
    rows = run_all(jobs, args.jobs)

    names = list(dict.fromkeys(r["scenario"] for r in rows))
    baseline = "bez_agentow" if "bez_agentow" in args.variants else args.variants[0]
    info = {"scenarios": names, "seeds": args.seeds, "variants": args.variants, "baseline": baseline,
            "kills": args.kill, "transport": args.transport, "git": git_version(),
            "command": "python eval/run_faza3.py " + " ".join(sys.argv[1:] if argv is None else argv)}
    agg = aggregate(rows, names, args.variants, baseline)
    save(args.out, rows, agg, info, args)
    print(f"\n{len(rows)} przebiegów w {time.time() - start:.0f} s. Wyniki: {args.out}, logi: {args.runs_dir}")
    return rows


if __name__ == "__main__":
    main()
