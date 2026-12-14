"""Symulator środowiska Smart Home.

Zasady:
  * ten sam seed -> ten sam przebieg świata,
  * każdy krok i każda akcja trafia do runs/<run_id>/events.jsonl,
  * komunikacja z agentami wyłącznie wiadomościami z contracts/api.md: przez broker MQTT
    albo przez szynę w pamięci podaną do run() (testy i ewaluacja).

Uruchomienie:
  python simulator/sim.py --config config/sim.json --seed 1 --run-id seed1
  python simulator/sim.py --offline --seed 1      # bez brokera, bez czekania
"""
import argparse
import json
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import actuators
import config
from clock import Clock
from faults import Faults, name
from logger import EventLog
from rng import make_rngs
from scenario import Scenario, apply_event
from sensors import Sensors, sensor_list
from world import energy, light, thermal
from world.house import World
from world.residents import Residents
from world.weather import Weather

TOPIC_CLOCK = "or/clock"
TOPIC_CONTROL = "or/control"
TOPIC_SENSOR = "or/sensors/{sensor_id}"
TOPIC_ACTUATOR_SET = "or/actuators/+/set"
TOPIC_ACTUATOR_ACK = "or/actuators/{actuator_id}/ack"
TOPIC_SIM_CONTROL = "or/sim/control"
TOPIC_USER_COMMAND = "or/user/command"
TOPIC_AGENT_MSG = "or/agents/+/msg"
TOPIC_AGENT_STATUS = "or/agents/+/status"
TOPIC_VIEWER = "sim/truth/state"  # prawda o domu: poza drzewem or/, żeby agent nie dostał jej przez or/#


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Symulator środowiska Smart Home")
    ap.add_argument("--config", default="config/sim.json")
    ap.add_argument("--scenario", help="plik scenariusza, nadpisuje wpis z configu")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--run-id")
    ap.add_argument("--tick-real-seconds", type=float)
    ap.add_argument("--offline", action="store_true", help="bez MQTT i bez czekania między krokami")
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--runs-dir", default="runs")
    return ap.parse_args(argv)


class Inbox:
    """Wiadomości odebrane przez MQTT (osobny wątek) czekające na pętlę główną."""

    def __init__(self):
        self.lock = threading.Lock()
        self.actions, self.controls, self.commands, self.agents = [], [], [], []

    def add(self, topic, raw):
        with self.lock:
            if topic == TOPIC_SIM_CONTROL:
                self.controls.append(raw)
            elif topic == TOPIC_USER_COMMAND:
                self.commands.append(raw)
            elif topic.startswith("or/actuators/") and topic.endswith("/set"):
                self.actions.append((topic.split("/")[2], raw))
            elif topic.startswith("or/agents/") and topic.endswith(("/msg", "/status")):
                self.agents.append((topic, raw))

    def take(self, name):
        """Zabiera wszystkie wiadomości danego rodzaju (w kolejności odbioru)."""
        with self.lock:
            items = getattr(self, name)
            setattr(self, name, [])
            return items


class BrokerError(Exception):
    pass


class Mqtt:
    """Połączenie z brokerem. paho importujemy dopiero tutaj, żeby tryb offline go nie wymagał."""

    def __init__(self, broker, port, run_id, inbox):
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"simulator-{run_id}")
        self.client.on_message = lambda client, userdata, msg: inbox.add(msg.topic, msg.payload)
        try:
            self.client.connect(broker, port)
        except OSError as e:
            raise BrokerError(f"nie można połączyć z brokerem MQTT {broker}:{port} ({e}). "
                              "Uruchom go poleceniem 'docker compose up -d' albo użyj --offline.")
        self.client.subscribe([(TOPIC_ACTUATOR_SET, 1), (TOPIC_SIM_CONTROL, 1), (TOPIC_USER_COMMAND, 1),
                               (TOPIC_AGENT_MSG, 1), (TOPIC_AGENT_STATUS, 1)])
        self.client.loop_start()

    def publish(self, topic, payload, qos=0):
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)

    def close(self):
        time.sleep(0.3)  # czas na wysłanie ostatnich wiadomości
        self.client.loop_stop()
        self.client.disconnect()


def read_json_object(raw):
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def handle_control(raw, clock, faults, noise, tick):
    """or/sim/control: pause, resume, speed, fault, noise.

    noise: słownik wspólny dla czujników i komend głosowych, więc zmiana działa od razu w obu miejscach.

    Zwraca (pola zdarzenia sim_control, zdarzenie fault albo None).
    Błędna komenda nic nie zmienia i trafia do logu z accepted = false i powodem, jak akcje agentów.
    """
    data = read_json_object(raw)
    cmd = data.get("cmd") if data else None
    fields = {"cmd": cmd, "factor": data.get("factor") if data else None}
    fault_event = None
    if data is None:
        reason = "invalid_json"
    elif cmd == "pause":
        clock.paused, reason = True, "ok"
    elif cmd == "resume":
        clock.paused, reason = False, "ok"
    elif cmd == "speed":
        factor = data.get("factor")
        if isinstance(factor, bool) or not isinstance(factor, (int, float)):
            reason = "invalid_value:factor"
        else:
            reason = "ok" if clock.set_speed(factor) else "out_of_range:factor"  # tempo spoza 0.1-20: bez zmian
    elif cmd == "fault":
        fault, target, duration = data.get("fault"), data.get("target"), data.get("duration_ticks")
        fields.update(fault=fault, target=target, duration_ticks=duration)
        reason = faults.check_live(fault, target, duration)
        if reason == "ok":
            fault_event = faults.start(fault, target, duration, tick, source="live")
    elif cmd == "noise":
        params = data.get("params")
        fields["params"] = params
        if not isinstance(params, dict) or not params:
            reason = "invalid_value:params"
        else:
            reason = config.noise_error(params) or "ok"
        if reason == "ok":  # jeden zły parametr odrzuca całą komendę
            noise.update(params)
    else:
        reason = f"unknown_cmd:{name(cmd)}"
    fields.update(accepted=reason == "ok", reason=reason)
    return fields, fault_event


def live_command(raw, world):
    """Komenda z or/user/command. Zwraca pola zdarzenia user_command albo None.

    Własne komendy symulatora (source = script) wracają z brokera i je pomijamy, bo są już w logu.
    Każda inna wiadomość trafia do logu; błędna z accepted = false i powodem, jak akcje agentów.
    """
    data = read_json_object(raw)
    if data is not None and data.get("source") == "script":
        return None
    data = data or {}
    text, room = data.get("text"), data.get("room")
    if not data:
        reason = "invalid_json"
    elif data.get("source") != "live":
        reason = "invalid_source"
    elif not isinstance(text, str) or not text.strip():
        reason = "missing_text"
    elif not isinstance(room, str) or room not in world.rooms:
        reason = "unknown_room"
    else:
        reason = "ok"
    return {"room": room, "text": text, "text_original": text, "source": data.get("source"),
            "speaker": data.get("speaker"), "expected": None, "accepted": reason == "ok", "reason": reason}


def agent_event(topic, raw, statuses):
    """Wiadomość z or/agents/<agent_id>/msg albo /status. Zwraca (typ zdarzenia w logu, pola) albo None.

    Symulator niczego tu nie ocenia, tylko zapisuje rozmowy do ewaluacji. statuses: ostatni znany stan
    każdego agenta. Broker trzyma statusy (retain) i agent powtarza je po ponownym połączeniu,
    więc do logu trafiają tylko zmiany.
    """
    agent_id, kind = topic.split("/")[2:4]
    data = read_json_object(raw)
    if kind == "msg":
        return "agent_msg", {"topic_agent": agent_id,
                             "msg": data if data is not None else {"_raw": raw.decode("utf-8", "replace")}}
    status = data.get("status") if data else None
    if agent_id in statuses and statuses[agent_id] == status:
        return None
    statuses[agent_id] = status
    return "agent_status", {"agent_id": agent_id, "status": status}


def step_physics(world, weather, clock, sim):
    """Krok fizyki w kolejności z sekcji 9.1: pogoda, rolety, ogrzewanie, temperatura, światło, energia."""
    physics = sim["physics"]
    dt_s = sim["minutes_per_tick"] * 60
    weather.step(world, clock, physics)
    light.step_blinds(world, physics)
    thermal.step_heaters(world, physics)
    thermal.step_temperatures(world, physics, dt_s)
    light.update_lux(world, physics)
    energy.step(world, physics, sim["tariff"], clock.hour(), dt_s)


def run(args, inbox=None, transport=None):
    """inbox: w testach można podać wiadomości bez brokera.

    transport: funkcja (inbox, run_id) -> obiekt z publish(topic, payload, qos=0) i close(), używana
    zamiast klasy Mqtt (np. mas.local_bus). Agenci odpowiadają w trakcie publish, więc nie ma na co
    czekać: przebieg idzie bez przerw czasu rzeczywistego.
    """
    cfg = config.load(args.config, seed=args.seed, scenario=args.scenario,
                      tick_real_seconds=args.tick_real_seconds)
    sim, scen = cfg["sim"], cfg["scenario"]
    seed = sim["seed"]

    rngs = make_rngs(seed)
    clock = Clock(scen["start_time"], sim["minutes_per_tick"])
    world = World(cfg, clock)
    weather = Weather(scen["weather"], rngs["weather"])
    # Światło dzienne na starcie, żeby mieszkańcy wiedzieli, czy jest ciemno (bez losowania pogody).
    weather.update(world, clock, sim["physics"])
    light.update_lux(world, sim["physics"])
    residents = Residents(world, rngs["residents"])
    sensor_ids = [sid for sid, _, _ in sensor_list(world)]
    faults = Faults(world, sim["random_faults"], rngs["faults"], sensor_ids, world.actuator_ids())
    sensors = Sensors(world, sim, scen, rngs["sensors"], faults)
    scenario = Scenario(scen, sim["minutes_per_tick"], rngs["commands"], sim["noise"])
    for event in scen["events"]:
        if event["type"] == "fault" and event["target"] not in sensor_ids + world.actuator_ids():
            raise config.ConfigError(f"scenariusz: awaria dla nieistniejącego urządzenia '{event['target']}'")

    run_id = args.run_id or f"seed{seed}_{datetime.now():%Y%m%d_%H%M%S}"
    inbox = inbox or Inbox()
    mqtt = None
    real_time = transport is None and not args.offline
    if transport:
        mqtt = transport(inbox, run_id)
    elif not args.offline:  # najpierw broker, żeby bez niego nie zostawał pusty katalog w runs/
        mqtt = Mqtt(args.broker, args.port, run_id, inbox)

    run_dir = Path(args.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    log = EventLog(run_dir / "events.jsonl")

    agent_statuses = {}

    def log_agents(messages, tick, now):
        for topic, raw in messages:
            event = agent_event(topic, raw, agent_statuses)
            if event:
                log.write(event[0], tick, now, **event[1])

    if mqtt:
        if real_time:
            time.sleep(0.5)
        mqtt.publish(TOPIC_CONTROL, {"event": "start", "run_id": run_id}, qos=1)
        if real_time:
            time.sleep(0.5)

    log.write("run_start", run_id=run_id, seed=seed, scenario=scen["name"], config=cfg)
    for _ in range(scen["ticks"]):
        tick, now = clock.tick, clock.iso()

        # 1. Sterowanie (pauza, tempo, awaria i szum na żywo). Pauza czeka tutaj, aż przyjdzie resume.
        while True:
            for raw in inbox.take("controls"):
                fields, fault_event = handle_control(raw, clock, faults, sim["noise"], tick)
                log.write("sim_control", tick, now, **fields)
                if fault_event:  # awaria włączona na żywo: w logu jak każda inna, z source = live
                    log.write("fault", tick, now, **fault_event)
            if not clock.paused:
                break
            time.sleep(0.1)

        # 2. Rozmowy agentów do logu, potem ich akcje odebrane od poprzedniego kroku, w kolejności odbioru.
        #    Akcje zabieramy ze skrzynki pierwsze: wiadomość, która przyszła przed akcją, na pewno jest
        #    wtedy w tej samej paczce, więc w logu rozmowa zawsze poprzedza swój rozkaz.
        #    Każda akcja dostaje odpowiedź na or/actuators/<actuator_id>/ack (przyjęta albo odrzucona z powodem).
        actions = inbox.take("actions")
        log_agents(inbox.take("agents"), tick, now)
        for actuator_id, raw in actions:
            result = actuators.handle(world, faults, actuator_id, raw, tick, sim["max_action_age_ticks"])
            log.write("action", tick, now, **result)
            if mqtt:
                mqtt.publish(TOPIC_ACTUATOR_ACK.format(actuator_id=actuator_id),
                             actuators.ack(result, tick, now), qos=1)

        # 3. Awarie (koniec tych, którym minął czas, ewentualnie losowa) i zdarzenia scenariusza.
        for event in faults.step(tick):
            log.write("fault", tick, now, **event)
        commands = []
        for event in scenario.due(tick):
            if event["type"] == "fault":
                # awaria ze scenariusza wygrywa z trwającą (np. włączoną na żywo), ale tamta dostaje w logu end
                ended = faults.end(event["target"])
                if ended:
                    log.write("fault", tick, now, **ended)
            log_type, fields = apply_event(event, tick, world, residents, faults, weather, scenario)
            if log_type == "user_command":
                commands.append(fields)  # publikacja i log w kroku 7
            else:
                log.write(log_type, tick, now, **fields)
        for raw in inbox.take("commands"):
            fields = live_command(raw, world)
            if fields:
                log.write("user_command", tick, now, **fields)

        # 4. Mieszkańcy.
        for action in residents.step():
            log.write("resident_action", tick, now, **action)

        # 5. Fizyka.
        step_physics(world, weather, clock, sim)

        # 6. Prawdziwy stan do logu.
        state = world.to_dict()
        log.write("state", tick, now, state=state)

        # 7. Publikacje: zegar, czujniki, komendy ze scenariusza, stan dla wizualizatora.
        if mqtt:
            mqtt.publish(TOPIC_CLOCK, {"tick": tick, "sim_time": now})
        for r in sensors.step(tick, now):
            # w wiadomości tick i sim_time pomiaru (przy opóźnieniu wcześniejsze niż bieżący krok)
            if mqtt and r["publish"]:
                mqtt.publish(TOPIC_SENSOR.format(sensor_id=r["sensor"]),
                             {"tick": r["tick"], "sim_time": r["sim_time"], "value": r["measured"], "unit": r["unit"]})
            log.write("sensor", tick, now, sensor=r["sensor"], true=r["true"], measured=r["measured"],
                      dropped=r["dropped"], delayed_from_tick=r["tick"], fault=r["fault"])
        for fields in commands:
            if mqtt:  # oczekiwany efekt (expected) zostaje tylko w logu
                mqtt.publish(TOPIC_USER_COMMAND, {"tick": tick, "room": fields["room"], "text": fields["text"],
                                                  "source": "script"}, qos=1)
            log.write("user_command", tick, now, **fields)
        if mqtt and sim["publish_viewer_state"]:
            mqtt.publish(TOPIC_VIEWER, {"tick": tick, "sim_time": now, "state": state})

        # 8. Czekanie w czasie rzeczywistym.
        if real_time:
            time.sleep(clock.real_seconds_per_tick(sim["tick_real_seconds"]))
        clock.advance()

    # Wiadomości wysłane w ostatnim kroku. Następnego kroku już nie ma, więc zapisujemy je z numerem ostatniego.
    log_agents(inbox.take("agents"), tick, now)
    log.write("run_end", run_id=run_id, ticks=scen["ticks"],
              energy_total_kwh=round(world.energy_total_kwh, 3),
              cost_total_pln=round(world.cost_total_pln, 3))
    if mqtt:
        mqtt.publish(TOPIC_CONTROL, {"event": "stop", "run_id": run_id}, qos=1)
        mqtt.close()
    log.close()
    return run_dir


def main(argv=None):
    args = parse_args(argv)
    try:
        run_dir = run(args)
    except config.ConfigError as e:
        sys.exit(f"Błąd konfiguracji: {e}")
    except BrokerError as e:
        sys.exit(f"Błąd: {e}")
    print(f"Zapisano: {run_dir / 'events.jsonl'}")


if __name__ == "__main__":
    main()
