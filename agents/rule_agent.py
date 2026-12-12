"""Agent regułowy (wariant klasyczny MAS): termostat jednego pokoju.

Jeden proces = jeden agent = jeden pokój z termostatem. Agent zna świat tylko z wiadomości MQTT
(contracts/api.md). Czyta temp_<pokój>, motion_<pokój> i setpoint_<pokój>, a nastawę wysyła
na or/actuators/thermostat_<pokój>/set. Na or/actuators/thermostat_<pokój>/ack sprawdza, czy
symulator przyjął rozkaz.

Decyzja zapada co decision_period_ticks kroków według or/clock (config/agents.json). Tę samą
kadencję ma wariant z LLM. Zegar kroku t przychodzi przed czujnikami z kroku t, więc decyzja
w kroku t opiera się na odczytach z kroku t-1 i wcześniejszych. Rozkaz wysłany w kroku t
symulator stosuje na początku kroku t+1.

Reguły (parametry w config/agents.json, sekcja rule_agent):
  R1 komfort:     ruch w ostatnich vacant_after_ticks krokach i temperatura < cold_below_c
                  -> nastawa comfort_c (o ile jest niższa)
  R2 oszczędność: brak ruchu od vacant_after_ticks kroków -> nastawa eco_c (o ile jest wyższa)
Ruch jest jedynym sygnałem obecności, więc agent nie uznaje pokoju za pusty, gdy czujnik ruchu
milknie (awaria sensor_offline): wtedy nie obniża nastawy. Bez świeżego odczytu temperatury
nie podnosi nastawy.

Uruchomienie (osobny proces dla każdego pokoju; wszystkie naraz: agents/run_rule_agents.py):
  python agents/rule_agent.py --room salon
  python agents/rule_agent.py --room salon --keep-running   # kilka przebiegów po kolei
"""
import argparse
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "config" / "agents.json"

# pokoje z termostatem (contracts/api.md: thermostat_<pokój> wszędzie oprócz korytarza)
ROOMS = ("salon", "kuchnia", "sypialnia", "pokoj_dziecka", "lazienka")
SENSORS = ("temp", "motion", "setpoint")


def load_config(path=DEFAULT_CONFIG):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class RuleAgent:
    """Przekonania i reguły agenta, bez MQTT (da się testować i użyć jako fallback)."""

    def __init__(self, room, params, period, agent_id=None):
        if room not in ROOMS:
            raise ValueError(f"pokój bez termostatu albo nieznany: {room}")
        self.room = room
        self.p = params
        self.period = period
        self.agent_id = agent_id or f"rule_agent_{room}"
        self.actuator_id = f"thermostat_{room}"
        self.reset()

    def reset(self):
        """Początek przebiegu: agent zapomina wszystko, co wiedział."""
        self.start_tick = None       # pierwszy krok widziany na or/clock
        self.temp = None             # (wartość, krok pomiaru)
        self.setpoint = None         # (wartość, krok pomiaru) z czujnika potwierdzenia
        self.last_motion = None      # krok pomiaru ostatniego wykrytego ruchu
        self.last_motion_msg = None  # krok pomiaru ostatniego odczytu ruchu (0 albo 1)
        self.sent = None             # (wartość, krok) ostatniego rozkazu

    # --- wejście ---

    def on_sensor(self, sensor_id, msg):
        """Odczyt z or/sensors/<sensor_id>. Pomija inne pokoje i odczyty starsze niż już znane."""
        kind, _, room = sensor_id.partition("_")
        value, tick = msg.get("value"), msg.get("tick")
        if room != self.room or kind not in SENSORS or not isinstance(tick, int):
            return
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        if kind == "motion":
            if self.last_motion_msg is None or tick >= self.last_motion_msg:
                self.last_motion_msg = tick
            if value and (self.last_motion is None or tick > self.last_motion):
                self.last_motion = tick
        else:
            current = getattr(self, kind)
            if current is None or tick >= current[1]:  # przy opóźnieniu nowszy pomiar wygrywa
                setattr(self, kind, (float(value), tick))

    def on_clock(self, tick):
        """Krok z or/clock. Co period kroków zwraca rozkaz do wysłania albo None."""
        if self.start_tick is None:
            self.start_tick = tick
        if tick % self.period != 0:
            return None
        return self.decide(tick)

    def on_ack(self, msg):
        """Odpowiedź symulatora. Odrzucony rozkaz nie blokuje kolejnej decyzji."""
        if msg.get("agent_id") != self.agent_id:
            return None
        if not msg.get("accepted") and self.sent and msg.get("request_tick") == self.sent[1]:
            self.sent = None
        return msg.get("reason")

    # --- decyzja ---

    def fresh(self, tick, now):
        return tick is not None and now - tick <= self.p["sensor_stale_ticks"]

    def rule(self, now):
        """Zwraca (nastawa, uzasadnienie) albo (None, None), gdy nic nie trzeba zmieniać."""
        p = self.p
        if self.setpoint is None:
            return None, None  # nie znamy nastawy, więc nie wiemy, czy coś zmieniać
        setpoint = self.setpoint[0]
        ref = self.last_motion if self.last_motion is not None else self.start_tick
        quiet = now - ref  # kroki bez ruchu (od startu agenta, jeśli ruchu jeszcze nie było)

        if self.last_motion is not None and quiet <= p["vacant_after_ticks"]:
            # R1: ktoś jest, a jest zimno
            if (self.temp is not None and self.fresh(self.temp[1], now)
                    and self.temp[0] < p["cold_below_c"] and setpoint < p["comfort_c"]):
                return p["comfort_c"], (f"R1 komfort: ruch {quiet} min temu, "
                                        f"temp {self.temp[0]:.2f} < {p['cold_below_c']} °C")
        elif quiet > p["vacant_after_ticks"] and setpoint > p["eco_c"]:
            # R2: od dawna nikogo; tylko gdy czujnik ruchu działa (milczący czujnik to nie pusty pokój)
            if self.fresh(self.last_motion_msg, now):
                return p["eco_c"], f"R2 oszczędność: brak ruchu od {quiet} min"
        return None, None

    def decide(self, now):
        """Rozkaz {value, agent_id, tick, reason} albo None."""
        value, reason = self.rule(now)
        if value is None:
            return None
        # ten sam rozkaz już poszedł: czekamy na potwierdzenie (np. aktuator z awarią go nie wykona)
        if self.sent and self.sent[0] == value and now - self.sent[1] < 2 * self.period:
            return None
        self.sent = (value, now)
        return {"value": value, "agent_id": self.agent_id, "tick": now, "reason": reason}


# ---------------------------------------------------------------------------- MQTT

def parse_args(argv):
    ap = argparse.ArgumentParser(description="Agent regułowy: termostat jednego pokoju")
    ap.add_argument("--room", required=True, choices=ROOMS)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG))
    ap.add_argument("--period", type=int, help="kadencja decyzji w krokach (domyślnie z configu)")
    ap.add_argument("--agent-id")
    ap.add_argument("--keep-running", action="store_true",
                    help="nie kończyć po przebiegu, tylko czekać na następny (seria seedów)")
    ap.add_argument("--broker", default="localhost")
    ap.add_argument("--port", type=int, default=1883)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    cfg = load_config(args.config)
    period = args.period or cfg["decision_period_ticks"]
    agent = RuleAgent(args.room, cfg["rule_agent"], period, args.agent_id)
    topic_set = f"or/actuators/{agent.actuator_id}/set"
    topic_ack = f"or/actuators/{agent.actuator_id}/ack"
    subscriptions = [("or/clock", 0), ("or/control", 1), (topic_ack, 1)] + \
                    [(f"or/sensors/{kind}_{args.room}", 0) for kind in SENSORS]
    stop = threading.Event()

    def log(text):
        print(f"[{agent.agent_id}] {text}", flush=True)

    def on_connect(client, userdata, flags, reason_code, properties):
        client.subscribe(subscriptions)  # także po ponownym połączeniu

    def on_message(client, userdata, msg):
        try:
            data = json.loads(msg.payload)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return
        if not isinstance(data, dict):
            return
        if msg.topic == "or/control":
            if data.get("event") == "start":
                agent.reset()
                log(f"start przebiegu {data.get('run_id')}")
            elif data.get("event") == "stop":
                log("koniec przebiegu")
                if not args.keep_running:
                    stop.set()
        elif msg.topic == "or/clock":
            if isinstance(data.get("tick"), int):
                action = agent.on_clock(data["tick"])
                if action:
                    client.publish(topic_set, json.dumps(action, ensure_ascii=False), qos=1)
                    log(f"krok {action['tick']}: nastawa {action['value']} °C ({action['reason']})")
        elif msg.topic == topic_ack:
            reason = agent.on_ack(data)
            if reason not in (None, "ok"):
                log(f"rozkaz z kroku {data.get('request_tick')} odrzucony: {reason}")
        else:
            agent.on_sensor(msg.topic.rsplit("/", 1)[-1], data)

    import paho.mqtt.client as mqtt
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=agent.agent_id)
    client.on_connect = on_connect
    client.on_message = on_message
    try:
        client.connect(args.broker, args.port)
    except OSError as e:
        sys.exit(f"Błąd: nie można połączyć z brokerem MQTT {args.broker}:{args.port} ({e}). "
                 "Uruchom go poleceniem 'docker compose up -d'.")
    client.loop_start()
    log(f"działa (kadencja co {period} kroków). Czeka na symulator, Ctrl+C kończy.")
    try:
        while not stop.wait(0.2):
            pass
    except KeyboardInterrupt:
        pass
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
