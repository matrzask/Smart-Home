"""Symulator środowiska Smart Home.

Zasady:
  * ten sam seed -> ten sam przebieg świata,
  * każdy krok i każda akcja trafia do runs/<run_id>/events.jsonl,
  * komunikacja z agentami wyłącznie przez broker MQTT (contracts/api.md).

Uruchomienie:
  python simulator/sim.py --config config/sim.json --seed 1 --run-id seed1
  python simulator/sim.py --offline --seed 1      # bez brokera, bez czekania
"""
import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import config
from clock import Clock
from faults import Faults
from logger import EventLog
from rng import make_rngs
from sensors import Sensors, sensor_list
from world import energy, light, thermal
from world.house import World
from world.residents import Residents
from world.weather import Weather

TOPIC_CLOCK = "or/clock"
TOPIC_CONTROL = "or/control"
TOPIC_SENSOR = "or/sensors/{sensor_id}"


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


class Mqtt:
    """Połączenie z brokerem. paho importujemy dopiero tutaj, żeby tryb offline go nie wymagał."""

    def __init__(self, broker, port, run_id):
        import paho.mqtt.client as mqtt
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"simulator-{run_id}")
        self.client.connect(broker, port)
        self.client.loop_start()

    def publish(self, topic, payload, qos=0):
        self.client.publish(topic, json.dumps(payload, ensure_ascii=False), qos=qos)

    def close(self):
        time.sleep(0.3)  # czas na wysłanie ostatnich wiadomości
        self.client.loop_stop()
        self.client.disconnect()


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


def run(args):
    cfg = config.load(args.config, seed=args.seed, scenario=args.scenario,
                      tick_real_seconds=args.tick_real_seconds)
    sim, scen = cfg["sim"], cfg["scenario"]
    seed = sim["seed"]

    run_id = args.run_id or f"seed{seed}_{datetime.now():%Y%m%d_%H%M%S}"
    run_dir = Path(args.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    log = EventLog(run_dir / "events.jsonl")

    rngs = make_rngs(seed)
    clock = Clock(scen["start_time"], sim["minutes_per_tick"])
    world = World(cfg, clock)
    weather = Weather(scen["weather"], rngs["weather"])
    # Światło dzienne na starcie, żeby mieszkańcy wiedzieli, czy jest ciemno (bez losowania pogody).
    weather.update(world, clock, sim["physics"])
    light.update_lux(world, sim["physics"])
    residents = Residents(world, rngs["residents"])
    faults = Faults(world, sim["random_faults"], rngs["faults"],
                    [sid for sid, _, _ in sensor_list(world)], world.actuator_ids())
    sensors = Sensors(world, sim, scen, rngs["sensors"], faults)

    mqtt = None
    if not args.offline:
        mqtt = Mqtt(args.broker, args.port, run_id)
        time.sleep(0.5)
        mqtt.publish(TOPIC_CONTROL, {"event": "start", "run_id": run_id}, qos=1)
        time.sleep(0.5)

    log.write("run_start", run_id=run_id, seed=seed, scenario=scen["name"], config=cfg)
    for _ in range(scen["ticks"]):
        tick, now = clock.tick, clock.iso()
        # 1. Sterowanie czasem (or/sim/control).
        # 2. Akcje agentów odebrane od poprzedniego kroku.
        # 3. Zdarzenia scenariusza (najpierw awarie: koniec tych, którym minął czas, i ewentualnie losowa).
        for event in faults.step(tick):
            log.write("fault", tick, now, **event)
        # 4. Mieszkańcy.
        for action in residents.step():
            log.write("resident_action", tick, now, **action)
        # 5. Fizyka.
        step_physics(world, weather, clock, sim)
        # 6. Prawdziwy stan do logu.
        log.write("state", tick, now, state=world.to_dict())
        # 7. Publikacje: zegar, czujniki, komendy, stan dla wizualizatora.
        if mqtt:
            mqtt.publish(TOPIC_CLOCK, {"tick": tick, "sim_time": now})
        for r in sensors.step(tick, now):
            # w wiadomości tick i sim_time pomiaru (przy opóźnieniu wcześniejsze niż bieżący krok)
            if mqtt and r["publish"]:
                mqtt.publish(TOPIC_SENSOR.format(sensor_id=r["sensor"]),
                             {"tick": r["tick"], "sim_time": r["sim_time"], "value": r["measured"], "unit": r["unit"]})
            log.write("sensor", tick, now, sensor=r["sensor"], true=r["true"], measured=r["measured"],
                      dropped=r["dropped"], delayed_from_tick=r["tick"], fault=r["fault"])
        # 8. Czekanie w czasie rzeczywistym.
        if not args.offline:
            time.sleep(clock.real_seconds_per_tick(sim["tick_real_seconds"]))
        clock.advance()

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
    print(f"Zapisano: {run_dir / 'events.jsonl'}")


if __name__ == "__main__":
    main()
