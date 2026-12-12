"""Ewaluacja przebiegów: metryki z fazy 1 (slajd 07) liczone z logu prawdziwego stanu.

Czyta runs/<run_id>/events.jsonl (albo events.jsonl.gz) zapisany przez symulator. Liczy wszystko
z prawdziwego stanu (zdarzenia state), akcji (action) i komend z oczekiwanym efektem (user_command),
nigdy z pomiarów, które widzą agenci.

Metryki jednego przebiegu:
  command_accuracy_pct  trafność komend: % komend z polem expected, po których prawdziwy stan aktuatorów
                        zgadza się z oczekiwanym efektem najpóźniej po deadline_ticks krokach
                        (z komendy, domyślnie 3)
  reaction_ticks        czas reakcji: kroki od komendy do pierwszej przyjętej akcji z poprawną wartością
                        na aktuatorze z expected (średnia z komend, na które była taka akcja);
                        reaction_s to to samo w sekundach czasu rzeczywistego (tick_real_seconds)
  energy_kwh, cost_pln  energia i koszt z run_end; cost_pln_day przeliczony na dobę
  discomfort_min        dyskomfort termiczny: minuty-osoby, w których mieszkaniec jest w pokoju
                        z termostatem, a temperatura odbiega od jego pref_now_c o więcej niż --tol (1 °C)
  discomfort_pct        to samo jako % minut-osób spędzonych w pokojach z termostatem
  unwanted_actions      niepożądane akcje: przyjęte akcje sprzeczne z prawdziwym stanem, bez komendy
                        w tym pokoju w ostatnich --command-window krokach:
                          - zgaszenie światła, gdy w pokoju jest ktoś, kto nie śpi,
                          - obniżenie nastawy w zajętym pokoju poniżej preferencji obecnych o więcej niż --tol
  actions, rejected, rejected_pct   liczba akcji agentów i odsetek odrzuconych (accepted: false)
  ineffective_actions   akcje przyjęte bez skutku (aktuator z awarią actuator_stuck)
  latency_ticks_mean    średnie opóźnienie akcji (krok zastosowania − tick z wiadomości agenta)
  faults                liczba awarii (start), osobno ze scenariusza, losowych i na żywo

Rozstrzyganie konfliktów i koszt LLM dojdą w fazach 3–4, gdy w logu będą wiadomości agent–agent
i wywołania LLM.

Użycie:
  python eval/summarize.py runs/seed1 runs/seed2 runs/seed3
  python eval/summarize.py "runs/agent_s*" --baseline "runs/bez_s*" --out eval/results/faza2 --save-logs

--baseline: przebiegi odniesienia (np. bez agentów). Oszczędność liczona parami z tym samym seedem
i scenariuszem, więc świat (pogoda, mieszkańcy, szum) jest identyczny i różnica wynika tylko z agentów.
--out: zapisuje runs.csv, summary.json i summary.md. --save-logs: dodatkowo spakowane logi i config
każdego przebiegu (runs/ jest w .gitignore, a wyniki muszą trafić do repozytorium).
"""
import argparse
import csv
import glob
import gzip
import json
import shutil
import statistics
import sys
from pathlib import Path

DEFAULT_DEADLINE = 3          # slajd 07: stan zgodny z oczekiwanym w ciągu 3 kroków
COMFORT_TOL_C = 1.0           # slajd 07: odchylenie od preferencji o więcej niż ±1 °C
COMMAND_WINDOW = 5            # tyle kroków po komendzie zmiana w pokoju nie jest „niepożądana”

# kolejność kolumn w tabelach; tylko liczby (średnia i odchylenie)
NUMERIC = [
    "command_accuracy_pct", "reaction_ticks", "reaction_s",
    "energy_kwh", "cost_pln", "cost_pln_day",
    "discomfort_min", "discomfort_pct",
    "unwanted_actions", "actions", "rejected", "rejected_pct", "ineffective_actions", "latency_ticks_mean",
    "faults",
]


# ---------------------------------------------------------------------------- wczytanie

def find_log(run_dir):
    run_dir = Path(run_dir)
    for name in ("events.jsonl", "events.jsonl.gz"):
        if (run_dir / name).exists():
            return run_dir / name
    return None


def read_events(path):
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def expand(patterns):
    """Rozwija wzorce (PowerShell nie rozwija runs/* sam) i zostawia katalogi z logiem."""
    dirs = []
    for p in patterns:
        matches = sorted(glob.glob(p)) or [p]
        for m in matches:
            if find_log(m) and m not in dirs:
                dirs.append(m)
            elif not find_log(m):
                print(f"pomijam {m}: brak events.jsonl", file=sys.stderr)
    return dirs


# ---------------------------------------------------------------------------- porównanie ze spec

def matches(actual, spec):
    """Czy wartość spełnia oczekiwanie: [lo, hi] to zakres, słownik to wszystkie pola, inaczej równość."""
    if isinstance(spec, list) and len(spec) == 2:
        return isinstance(actual, (int, float)) and not isinstance(actual, bool) and spec[0] <= actual <= spec[1]
    if isinstance(spec, dict):
        return isinstance(actual, dict) and all(k in actual and matches(actual[k], v) for k, v in spec.items())
    if isinstance(spec, float) or isinstance(actual, float):
        return isinstance(actual, (int, float)) and abs(actual - spec) < 1e-6
    return actual == spec


def actuator_value(room, kind):
    """Prawdziwa wartość aktuatora w stanie pokoju, w tej samej postaci co w expected."""
    if kind == "light":
        lamp = dict(room["lamp"])
        if not lamp.get("on"):
            lamp["brightness"] = 0  # zgaszona lampa świeci na 0%, niezależnie od zapamiętanej jasności
        return lamp
    if kind == "blinds":
        return room.get("blinds_pos")
    if kind == "thermostat":
        return room.get("setpoint_c")
    if kind == "audio":
        return room.get("audio")
    return None


def split_actuator(actuator_id):
    kind, _, room = actuator_id.partition("_")
    return kind, room


def value_after(room, kind, value):
    """Wartość aktuatora po zastosowaniu akcji (light i audio mogą przyjść z częścią pól)."""
    if kind in ("light", "audio") and isinstance(value, dict):
        base = dict(room["lamp"] if kind == "light" else (room.get("audio") or {}))
        base.update(value)
        if kind == "light" and not base.get("on"):
            base["brightness"] = 0
        return base
    return value


# ---------------------------------------------------------------------------- metryki

def commands(events, states, default_deadline):
    """Trafność i czas reakcji dla komend z oczekiwanym efektem."""
    actions = [e for e in events if e["type"] == "action" and e.get("accepted")]
    results = []
    for cmd in events:
        if cmd["type"] != "user_command" or not cmd.get("expected") or not cmd.get("accepted", True):
            continue
        expected = dict(cmd["expected"])
        deadline = expected.pop("deadline_ticks", default_deadline)
        t0 = cmd["tick"]

        # stan zgodny z oczekiwanym w którymkolwiek kroku po komendzie, najpóźniej t0 + deadline
        ok_tick = None
        for t in range(t0 + 1, t0 + deadline + 1):
            st = states.get(t)
            if st and all(_room_matches(st, act, spec) for act, spec in expected.items()):
                ok_tick = t
                break

        # pierwsza przyjęta akcja z poprawną wartością na którymś z oczekiwanych aktuatorów
        reaction = None
        for a in actions:
            if a["tick"] <= t0 or a["actuator"] not in expected:
                continue
            kind, room = split_actuator(a["actuator"])
            before = states.get(a["tick"] - 1) or states.get(a["tick"])
            if before and room in before["rooms"]:
                after = value_after(before["rooms"][room], kind, a["payload"].get("value"))
                if matches(after, expected[a["actuator"]]):
                    reaction = a["tick"] - t0
                    break

        results.append({"tick": t0, "room": cmd.get("room"), "text": cmd.get("text_original", cmd.get("text")),
                        "ok": ok_tick is not None, "ok_tick": ok_tick, "reaction_ticks": reaction})
    return results


def _room_matches(state, actuator_id, spec):
    kind, room = split_actuator(actuator_id)
    if room not in state["rooms"]:
        return False
    return matches(actuator_value(state["rooms"][room], kind), spec)


def discomfort(states, thermostat_rooms, tol, minutes_per_tick):
    """Minuty-osoby z |temp − pref| > tol w pokojach z termostatem (korytarz tylko się przechodzi)."""
    bad = total = 0
    for st in states.values():
        for person in st.get("residents", {}).values():
            room = st["rooms"].get(person.get("location"))
            if person.get("location") not in thermostat_rooms or room is None:
                continue
            total += minutes_per_tick
            if abs(room["temp_c"] - person["pref_now_c"]) > tol:
                bad += minutes_per_tick
    return bad, total


def unwanted(events, states, tol, window):
    """Przyjęte akcje sprzeczne z prawdziwym stanem, wykonane bez komendy w tym pokoju."""
    command_ticks = {}
    for e in events:
        if e["type"] == "user_command" and e.get("accepted", True):
            command_ticks.setdefault(e.get("room"), []).append(e["tick"])
    found = []
    for a in events:
        if a["type"] != "action" or not a.get("accepted"):
            continue
        kind, room = split_actuator(a["actuator"])
        before = states.get(a["tick"] - 1)  # stan, który agent miał przed sobą, zanim akcja zadziałała
        if before is None or room not in before["rooms"]:
            continue
        if any(0 <= a["tick"] - t <= window for t in command_ticks.get(room, [])):
            continue  # zmiana na polecenie użytkownika jest jego decyzją
        r = before["rooms"][room]
        people = [before["residents"][p] for p in r.get("occupants", []) if p in before.get("residents", {})]
        if not people:
            continue
        value = a["payload"].get("value")
        if kind == "light":
            after = value_after(r, kind, value)
            was_on = r["lamp"].get("on") and r["lamp"].get("brightness", 0) > 0
            awake = [p for p in people if p.get("activity") != "sleep"]
            if was_on and after.get("brightness", 0) == 0 and awake:
                found.append({"tick": a["tick"], "actuator": a["actuator"], "why": "light_off_occupied"})
        elif kind == "thermostat" and isinstance(value, (int, float)):
            if value < r["setpoint_c"] and value < min(p["pref_now_c"] for p in people) - tol:
                found.append({"tick": a["tick"], "actuator": a["actuator"], "why": "setpoint_below_pref"})
    return found


def metrics(events, tol=COMFORT_TOL_C, deadline=DEFAULT_DEADLINE, window=COMMAND_WINDOW):
    start = next((e for e in events if e["type"] == "run_start"), {})
    end = next((e for e in events if e["type"] == "run_end"), None)
    cfg = start.get("config", {})
    sim = cfg.get("sim", {})
    house = cfg.get("house", {})
    minutes_per_tick = sim.get("minutes_per_tick", 1)
    tick_s = sim.get("tick_real_seconds", 2.0)

    states = {e["tick"]: e["state"] for e in events if e["type"] == "state"}
    if not states:
        raise ValueError("w logu nie ma zdarzeń state")
    last = states[max(states)]
    thermostat_rooms = {r for r, spec in house.get("rooms", {}).items() if spec.get("thermostat")} \
        or {r for r, room in last["rooms"].items() if room.get("setpoint_c") is not None}

    cmds = commands(events, states, deadline)
    reactions = [c["reaction_ticks"] for c in cmds if c["reaction_ticks"] is not None]

    energy = end["energy_total_kwh"] if end else last["energy_total_kwh"]
    cost = end["cost_total_pln"] if end else last["cost_total_pln"]
    sim_minutes = len(states) * minutes_per_tick

    bad, total = discomfort(states, thermostat_rooms, tol, minutes_per_tick)

    acts = [e for e in events if e["type"] == "action"]
    rejected = [a for a in acts if not a.get("accepted")]
    latencies = [a["latency_ticks"] for a in acts if a.get("latency_ticks") is not None]
    reasons = {}
    for a in rejected:
        reasons[a["reason"]] = reasons.get(a["reason"], 0) + 1

    faults = [e for e in events if e["type"] == "fault" and e.get("phase") == "start"]
    fault_sources = {}
    for f in faults:
        fault_sources[f["source"]] = fault_sources.get(f["source"], 0) + 1

    bad_actions = unwanted(events, states, tol, window)

    def mean(xs):
        return statistics.mean(xs) if xs else None

    return {
        "run_id": start.get("run_id"),
        "scenario": start.get("scenario"),
        "seed": start.get("seed"),
        "ticks": len(states),
        "agents": sorted({a["agent_id"] for a in acts if a.get("agent_id")}),
        "commands": len(cmds),
        "command_accuracy_pct": 100.0 * sum(c["ok"] for c in cmds) / len(cmds) if cmds else None,
        "reaction_ticks": mean(reactions),
        "reaction_s": mean(reactions) * tick_s if reactions else None,
        "energy_kwh": energy,
        "cost_pln": cost,
        "cost_pln_day": cost * 1440 / sim_minutes,
        "discomfort_min": bad,
        "discomfort_pct": 100.0 * bad / total if total else None,
        "unwanted_actions": len(bad_actions),
        "actions": len(acts),
        "rejected": len(rejected),
        "rejected_pct": 100.0 * len(rejected) / len(acts) if acts else None,
        "rejected_by_reason": reasons,
        "ineffective_actions": sum(1 for a in acts if a.get("accepted") and not a.get("effective")),
        "latency_ticks_mean": mean(latencies),
        "faults": len(faults),
        "faults_by_source": fault_sources,
        "details": {"commands": cmds, "unwanted": bad_actions},
    }


# ---------------------------------------------------------------------------- podsumowanie

def aggregate(rows):
    out = {}
    for key in NUMERIC:
        vals = [r[key] for r in rows if r.get(key) is not None]
        if not vals:
            out[key] = {"n": 0, "mean": None, "sd": None}
            continue
        out[key] = {"n": len(vals), "mean": statistics.mean(vals),
                    "sd": statistics.stdev(vals) if len(vals) > 1 else None}
    return out


def savings(rows, base_rows):
    """Zmiana kosztu i dyskomfortu względem przebiegu odniesienia z tym samym seedem i scenariuszem."""
    base = {(r["scenario"], r["seed"]): r for r in base_rows}
    pairs = []
    for r in rows:
        b = base.get((r["scenario"], r["seed"]))
        if not b:
            print(f"{r['run_id']}: brak przebiegu odniesienia dla seeda {r['seed']}", file=sys.stderr)
            continue
        pairs.append({
            "run_id": r["run_id"], "baseline": b["run_id"], "seed": r["seed"],
            "cost_change_pct": 100.0 * (r["cost_pln"] - b["cost_pln"]) / b["cost_pln"],
            "discomfort_change_min": r["discomfort_min"] - b["discomfort_min"],
        })
    return pairs


def fmt(x, digits=2):
    if x is None:
        return "–"
    if isinstance(x, float):
        return f"{x:.{digits}f}"
    return str(x)


def markdown(rows, agg, pairs, args):
    lines = ["# Podsumowanie przebiegów", ""]
    scen = sorted({str(r["scenario"]) for r in rows})
    lines += [f"Scenariusz: {', '.join(scen)}. Przebiegi: {len(rows)}. "
              f"Tolerancja komfortu ±{args.tol} °C, domyślny termin komendy {args.deadline} kroki.", ""]
    cols = ["run_id", "seed", "agents", "command_accuracy_pct", "reaction_ticks", "cost_pln", "energy_kwh",
            "discomfort_min", "discomfort_pct", "unwanted_actions", "actions", "rejected_pct", "faults"]
    lines.append("| " + " | ".join(cols) + " |")
    lines.append("|" + "---|" * len(cols))
    for r in rows:
        cells = [", ".join(r[c]) or "brak" if c == "agents" else fmt(r[c]) for c in cols]
        lines.append("| " + " | ".join(cells) + " |")
    lines += ["", "| metryka | średnia | odch. std. | n |", "|---|---|---|---|"]
    for key, v in agg.items():
        lines.append(f"| {key} | {fmt(v['mean'])} | {fmt(v['sd'])} | {v['n']} |")
    if pairs:
        lines += ["", "Względem przebiegów odniesienia (ten sam seed i scenariusz):", "",
                  "| run_id | odniesienie | zmiana kosztu % | zmiana dyskomfortu [min] |", "|---|---|---|---|"]
        for p in pairs:
            lines.append(f"| {p['run_id']} | {p['baseline']} | {fmt(p['cost_change_pct'])} "
                         f"| {fmt(p['discomfort_change_min'])} |")
    return "\n".join(lines) + "\n"


def save(rows, agg, pairs, run_dirs, args):
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    flat = [k for k in ["run_id", "scenario", "seed", "ticks", "commands"] + NUMERIC]
    with open(out / "runs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(flat + ["agents", "rejected_by_reason", "faults_by_source"])
        for r in rows:
            w.writerow([r[k] for k in flat] + [";".join(r["agents"]), json.dumps(r["rejected_by_reason"]),
                                               json.dumps(r["faults_by_source"])])
    summary = {"settings": {"tol_c": args.tol, "deadline_ticks": args.deadline, "command_window": args.command_window},
               "runs": rows, "aggregate": agg, "vs_baseline": pairs}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "summary.md").write_text(markdown(rows, agg, pairs, args), encoding="utf-8")
    if args.save_logs:
        for d in run_dirs:
            dst = out / "runs" / Path(d).name
            dst.mkdir(parents=True, exist_ok=True)
            log = find_log(d)
            if log.suffix == ".gz":
                shutil.copy(log, dst / log.name)
            else:
                with open(log, "rb") as src, gzip.open(dst / "events.jsonl.gz", "wb") as gz:
                    shutil.copyfileobj(src, gz)
            if (Path(d) / "config.json").exists():
                shutil.copy(Path(d) / "config.json", dst / "config.json")
    print(f"\nZapisano w {out}")


def evaluate(run_dirs, args):
    rows = []
    for d in run_dirs:
        m = metrics(read_events(find_log(d)), args.tol, args.deadline, args.command_window)
        m["run_id"] = m["run_id"] or Path(d).name
        rows.append(m)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description="Metryki przebiegów z events.jsonl (prawdziwy stan).")
    ap.add_argument("runs", nargs="+", help="katalogi przebiegów (runs/<id>), można podać wzorzec")
    ap.add_argument("--baseline", nargs="+", default=[], help="przebiegi odniesienia, np. bez agentów")
    ap.add_argument("--out", help="katalog na runs.csv, summary.json, summary.md")
    ap.add_argument("--save-logs", action="store_true", help="z --out: zapisz też spakowane logi i config")
    ap.add_argument("--tol", type=float, default=COMFORT_TOL_C, help="tolerancja komfortu [°C]")
    ap.add_argument("--deadline", type=int, default=DEFAULT_DEADLINE,
                    help="termin wykonania komendy [kroki], gdy komenda nie ma deadline_ticks")
    ap.add_argument("--command-window", type=int, default=COMMAND_WINDOW,
                    help="ile kroków po komendzie zmiana w pokoju nie jest niepożądana")
    args = ap.parse_args(argv)
    if args.save_logs and not args.out:
        ap.error("--save-logs wymaga --out")

    run_dirs = expand(args.runs)
    if not run_dirs:
        ap.error("nie znaleziono żadnego przebiegu z events.jsonl")
    rows = evaluate(run_dirs, args)
    pairs = savings(rows, evaluate(expand(args.baseline), args)) if args.baseline else []

    cols = ["seed", "command_accuracy_pct", "reaction_ticks", "cost_pln", "discomfort_min",
            "unwanted_actions", "actions", "rejected_pct", "faults"]
    print(f"{'run_id':<20}" + "".join(f"{c:>22}" for c in cols))
    for r in rows:
        print(f"{str(r['run_id']):<20}" + "".join(f"{fmt(r[c]):>22}" for c in cols))
    agg = aggregate(rows)
    print(f"\nn = {len(rows)} przebiegów")
    for key, v in agg.items():
        if v["n"]:
            print(f"{key:>22}: średnia {fmt(v['mean'])}, odch. std. {fmt(v['sd'])}")
    for p in pairs:
        print(f"{p['run_id']} vs {p['baseline']}: koszt {p['cost_change_pct']:+.1f}%, "
              f"dyskomfort {p['discomfort_change_min']:+.0f} min")
    if len(rows) < 2:
        print("Rozrzut wymaga co najmniej 2 przebiegów.")
    if args.out:
        save(rows, agg, pairs, run_dirs, args)
    return rows


if __name__ == "__main__":
    main()
