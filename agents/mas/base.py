"""Wspólna część wszystkich agentów MAS, bez MQTT.

Agent to obiekt, który dostaje wiadomości (handle) i zwraca wiadomości do wysłania.
Nie wie, czy łączy go prawdziwy broker (runner.py, osobny proces), czy szyna w pamięci
(local_bus.py, testy i ewaluacja). Dzięki temu ten sam kod działa w obu trybach.

Czas agent zna tylko z or/clock. Wszystkie terminy liczymy w krokach symulacji.
"""
import random
import uuid

from mas import messages as m


class Agent:
    role = "agent"

    def __init__(self, agent_id, cfg):
        self.id = agent_id
        self.cfg = cfg                       # cały config/agents.json
        self.p = cfg["mas"]                  # parametry MAS
        self.period = cfg["decision_period_ticks"]
        self.peers = {}                      # agent_id -> "online" / "offline" (or/agents/<id>/status)
        self.finished = False                # koniec przebiegu (or/control: stop)
        self._start(None)

    def _start(self, run_id):
        self.run_id = run_id
        # Ten sam przebieg ma te same conversation_id, więc log w trybie lokalnym jest powtarzalny.
        # Agent uruchomiony w połowie przebiegu nie zna run_id i losuje je normalnie.
        self._ids = random.Random(f"{run_id}:{self.id}") if run_id else random.Random()
        self.now = None                      # bieżący krok z or/clock
        self.sim_time = None                 # "2027-01-11T17:05:00"
        self._last_period = None             # numer okresu, w którym zapadła ostatnia decyzja
        self.suspects = {}                   # agent_id -> krok, do którego uznajemy go za milczącego
        self.conversations = {}              # (conversation_id, odbiorca) -> {"receiver", "deadline", ...}
        self._out = []
        self.reset()

    # --- do nadpisania w konkretnym agencie ---

    def reset(self):
        """Początek przebiegu: agent zapomina wszystko, co wiedział."""

    def extra_subscriptions(self):
        """[(temat, qos)] oprócz zegara, sterowania, statusów i własnej skrzynki."""
        return []

    def on_tick(self, tick):
        """Każdy krok zegara."""

    def on_decision(self, tick):
        """Krok decyzyjny: raz na decision_period_ticks kroków, po on_tick."""

    def on_sensor(self, kind, room, value, tick):
        """Odczyt czujnika. tick to krok pomiaru, nie odbioru."""

    def on_command(self, data):
        """Polecenie domownika z or/user/command."""

    def on_ack(self, actuator_id, data):
        """Odpowiedź symulatora na rozkaz tego agenta."""

    def on_message(self, msg):
        """Poprawna wiadomość od innego agenta, zaadresowana do mnie albo do wszystkich."""

    def on_timeout(self, conversation_id, conv):
        """Odbiorca nie odpowiedział w terminie."""

    def on_peer(self, agent_id, status):
        """Inny agent zniknął ("offline") albo wrócił ("online")."""

    # --- wejście ---

    def subscriptions(self):
        return [(m.T_CLOCK, 0), (m.T_CONTROL, 1), (m.msg_topic(self.id), 1), (m.T_ALL_MSG, 1),
                (m.T_ANY_STATUS, 1)] + list(self.extra_subscriptions())

    def handle(self, topic, data):
        """Przetwarza jedną wiadomość. Zwraca [(temat, treść, qos)] do opublikowania."""
        self._out = []
        if isinstance(data, dict):
            self._dispatch(topic.split("/"), topic, data)
        out, self._out = self._out, []
        return out

    def _dispatch(self, parts, topic, data):
        if topic == m.T_CONTROL:
            if data.get("event") == "start":
                self.finished = False
                self._start(data.get("run_id"))
            elif data.get("event") == "stop":
                self.finished = True
        elif topic == m.T_CLOCK:
            if _is_int(data.get("tick")):
                self._clock(data["tick"], data.get("sim_time"))
        elif topic == m.T_COMMAND:
            self.on_command(data)
        elif parts[:2] == ["or", "sensors"] and len(parts) == 3:
            value, tick = data.get("value"), data.get("tick")
            if _is_int(tick) and isinstance(value, (int, float)) and not isinstance(value, bool):
                from mas.house import split_sensor
                self.on_sensor(*split_sensor(parts[2]), value, tick)
        elif parts[:2] == ["or", "actuators"] and parts[-1] == "ack":
            if data.get("agent_id") == self.id:
                self.on_ack(parts[2], data)
        elif parts[:2] == ["or", "agents"] and parts[-1] == "status":
            self._status(parts[2], data.get("status"))
        elif parts[:2] == ["or", "agents"] and parts[-1] == "msg":
            self._message(data)

    def _clock(self, tick, sim_time):
        if self.now is not None and tick < self.now:  # nowy przebieg, a wiadomość start nie dotarła
            self._start(None)
        self.now, self.sim_time = tick, sim_time
        for key, conv in list(self.conversations.items()):
            if tick > conv["deadline"]:
                del self.conversations[key]
                self.suspects[conv["receiver"]] = tick + self.p["suspect_ticks"]
                self.on_timeout(key[0], conv)
        self.on_tick(tick)
        # numer okresu zamiast tick % period == 0: zgubiona wiadomość or/clock (QoS 0) nie kasuje decyzji
        if tick // self.period != self._last_period:
            self._last_period = tick // self.period
            self.on_decision(tick)

    def _status(self, agent_id, status):
        if agent_id == self.id or status not in ("online", "offline"):
            return
        before = self.peers.get(agent_id)
        self.peers[agent_id] = status
        if status == "online":
            self.suspects.pop(agent_id, None)
        if before != status and not (before is None and status == "online"):
            self.on_peer(agent_id, status)

    def _message(self, msg):
        error = m.check(msg)
        if error:
            # nie odpowiadamy na wiadomości informacyjne i odpowiedzi, żeby nie odbijać błędów w kółko
            if isinstance(msg.get("sender"), str) and msg.get("performative") in ("request", "propose"):
                self.reply(msg, "reject", {"type": "format_error"}, error)
            return
        if msg["sender"] == self.id or msg["receiver"] not in (self.id, m.ALL):
            return
        self.suspects.pop(msg["sender"], None)  # odezwał się, więc żyje
        self.on_message(msg)

    # --- wyjście ---

    def new_conversation(self):
        return str(uuid.UUID(int=self._ids.getrandbits(128), version=4))

    def send(self, performative, receiver, content, reason, conversation_id=None, expect_reply=False, **data):
        """Wysyła wiadomość. Z expect_reply pilnuje terminu odpowiedzi (on_timeout).
        data: cokolwiek, co agent chce pamiętać o tej rozmowie. Zwraca conversation_id."""
        cid = conversation_id or self.new_conversation()
        self._out.append((m.msg_topic(receiver),
                          m.build(performative, self.id, receiver, content, self.now or 0, reason, cid), 1))
        if expect_reply:
            self.conversations[cid, receiver] = {"receiver": receiver,
                                                 "deadline": (self.now or 0) + self.p["reply_timeout_ticks"], **data}
        return cid

    def reply(self, msg, performative, content, reason):
        self.send(performative, msg["sender"], content, reason, conversation_id=msg.get("conversation_id"))

    def close_conversation(self, msg):
        """Rozmowa, której dotyczy odpowiedź msg (i koniec pilnowania terminu). None, gdy takiej nie ma."""
        return self.conversations.pop((msg["conversation_id"], msg["sender"]), None)

    def publish_action(self, actuator_id, value, reason):
        """Rozkaz dla symulatora. Wolno wołać tylko po akceptacji walidatora (safety.py)."""
        self._out.append((m.set_topic(actuator_id),
                          {"value": value, "agent_id": self.id, "tick": self.now, "reason": reason}, 1))

    # --- pomocnicze ---

    def alive(self, agent_id):
        """False, gdy broker zgłosił zniknięcie agenta albo agent nie odpowiedział w terminie."""
        if self.peers.get(agent_id) == "offline":
            return False
        return self.now is None or self.suspects.get(agent_id, -1) < self.now

    def minute_of_day(self):
        """Minuta doby z czasu symulacji (17:05 -> 1025) albo None przed pierwszym krokiem."""
        if not self.sim_time:
            return None
        return int(self.sim_time[11:13]) * 60 + int(self.sim_time[14:16])


def _is_int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def hhmm(text):
    """'20:30' -> 1230."""
    h, minute = text.split(":")
    return int(h) * 60 + int(minute)


def in_window(minute, start, end):
    """Czy minuta doby mieści się w przedziale 'HH:MM'-'HH:MM' (może przechodzić przez północ)."""
    start, end = hhmm(start), hhmm(end)
    return start <= minute < end if start < end else (minute >= start or minute < end)
