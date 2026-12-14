"""Agenci urządzeń: światło, rolety, ogrzewanie, audio. Każdy steruje jednym rodzajem urządzeń w całym domu.

Droga rozkazu:
  polityka chce zmiany -> propose do koordynatora -> accept -> execute() (walidator) -> symulator -> ack
  -> czujnik potwierdzenia pokazuje skutek.
Komenda domownika przychodzi od razu jako request settings i też przechodzi przez execute().
Gdy koordynator nie działa, agent wykonuje swoje propozycje sam, ale pilnuje ustaleń, które zapamiętał.

Przyjęty rozkaz (ack) nie znaczy wykonany: zablokowane urządzenie widać dopiero na czujniku potwierdzenia.
"""
from mas import messages as m
from mas.base import Agent
from mas.house import CONFIRM_SENSOR, DEVICE_AGENT, DEVICES, split_actuator
from mas.policies import make_policy
from mas.safety import SafetyValidator, compatible, turns_off

COORDINATOR = "coordinator"
LEVEL = {"light": "brightness", "audio": "volume"}  # pole, które pokazuje czujnik potwierdzenia
# pokój, o którym nic pewnego nie wiemy: agent pokoju milczy albo nie działa
UNKNOWN_ROOM = {"mode": "UNKNOWN", "p_occupied": None, "empty_ticks": 0, "temp_c": None, "temp_status": "offline",
                "temp_age": None, "motion_status": "offline", "lux": None, "lux_status": "offline",
                "window_open": None, "door_open": None}


def meets(known, wanted):
    """Czy znany stan urządzenia spełnia żądaną wartość."""
    if known is None:
        return False
    if not isinstance(wanted, dict):
        return abs(known - wanted) < 0.01
    if turns_off(wanted):
        return not known.get("on")
    return all(known.get(key) == x for key, x in wanted.items())


class DeviceAgent(Agent):
    kind = None  # rodzaj aktuatora

    def __init__(self, cfg):
        agent_id = DEVICE_AGENT[self.kind]
        self.role = agent_id
        self.actuators = [f"{self.kind}_{room}" for room in DEVICES[self.kind]]
        self.policy = make_policy(agent_id, cfg)
        self.validator = SafetyValidator(cfg)
        super().__init__(agent_id, cfg)

    def reset(self):
        self.d = self.p["device"]
        self.started = None      # pierwszy krok zegara
        self.rooms = {}          # pokój -> (room_state, krok odbioru)
        self.window_since = {}   # pokój -> krok, od którego okno jest otwarte
        self.known = {}          # actuator_id -> (wartość, krok): ostatni znany stan urządzenia
        self.pending = {}        # actuator_id -> rozkaz, który czeka na ack albo na potwierdzenie
        self.claims = {}         # actuator_id -> {value, priority, until_tick, source}: ustalenia z komend
        self.faults = {}         # actuator_id -> {"status": "stuck" / "rejected", "detail"}
        self.blocked = {}        # actuator_id -> krok, do którego nie próbujemy ruszać zaciętego urządzenia
        self.redo = {}           # actuator_id -> krok, od którego trzeba ponowić ustalenie z komendy
        self.banned = {}         # actuator_id -> wartości odrzucone przez symulator w tym przebiegu
        self.refused = {}        # actuator_id -> (wartość, priorytet, krok): odmowa koordynatora i do kiedy czekać

    def extra_subscriptions(self):
        out = []
        for actuator_id in self.actuators:
            room = split_actuator(actuator_id)[1]
            out += [(m.sensor_topic(f"{CONFIRM_SENSOR[self.kind]}_{room}"), 0), (m.ack_topic(actuator_id), 1)]
        return out

    # ------------------------------------------------------------------ decyzje

    def on_tick(self, tick):
        if self.started is None:
            self.started = tick
        self.claims = {a: c for a, c in self.claims.items() if c["until_tick"] >= tick}
        for actuator_id, order in list(self.pending.items()):
            since = order["tick"] if order["ack_tick"] is None else order["ack_tick"]
            if tick - since > self.d["confirm_give_up_ticks"]:
                # milczy czujnik potwierdzenia, a nie urządzenie: nie ogłaszamy awarii, ale stanu nie znamy
                del self.pending[actuator_id]
                self.known.pop(actuator_id, None)

    def on_decision(self, tick):
        self._redo_claims(tick)
        for action in self.wants():
            if self._worth_trying(action, tick):
                if self.alive(COORDINATOR):
                    self.send("propose", COORDINATOR,
                              {"type": "proposal", **{k: action[k] for k in ("actuator_id", "value", "priority")}},
                              action["reason"], expect_reply=True, action=action)
                else:
                    self._act_alone(action)

    def wants(self):
        """Czego chce polityka przy obecnych przekonaniach."""
        if self.minute_of_day() is None:
            return []
        return self.policy.decide(self.beliefs())["actions"]

    def beliefs(self):
        return {"tick": self.now, "sim_time": self.sim_time, "minute": self.minute_of_day(),
                "rooms": self.known_rooms(),
                "devices": {a: {"value": self.current(a), "status": self.faults.get(a, {}).get("status", "ok")}
                            for a in self.actuators}}

    def known_rooms(self):
        now, out, limit = self.now or 0, {}, self.d["room_state_stale_ticks"]
        for room in DEVICES["light"]:  # światło jest w każdym pokoju
            state, received = self.rooms.get(room, (None, self.started or 0))
            if now - received > limit or not self.alive(f"room_agent_{room}"):
                out[room] = {**UNKNOWN_ROOM, "room": room, "window_open_ticks": 0}
            elif state is not None:  # na początku przebiegu pokoju bez wiadomości po prostu nie ma na liście
                out[room] = {**state, "window_open_ticks": now - self.window_since.get(room, now)}
                if state["mode"] == "EMPTY":
                    out[room]["empty_ticks"] += now - received
        return out

    def current(self, actuator_id):
        """Stan urządzenia, a gdy rozkaz jest w drodze, stan po jego wykonaniu. None: nie wiadomo."""
        known = self.known.get(actuator_id, (None, None))[0]
        order = self.pending.get(actuator_id)
        return self._merge(known, order["value"]) if order else known

    @staticmethod
    def _merge(known, value):
        """Rozkaz dla światła i audio może zmieniać tylko część pól."""
        return {**(known or {}), **value} if isinstance(value, dict) else value

    def _worth_trying(self, action, tick):
        actuator_id, value = action["actuator_id"], action["value"]
        if meets(self.current(actuator_id), value) or value in self.banned.get(actuator_id, []):
            return False
        if tick < self.blocked.get(actuator_id, tick):
            return False
        refused = self.refused.get(actuator_id)
        if refused and refused[:2] == (value, action["priority"]) and tick < refused[2]:
            return False
        return not any(conv["action"]["actuator_id"] == actuator_id for conv in self.conversations.values())

    def _act_alone(self, action):
        """Koordynator nie działa: wykonujemy własną propozycję, o ile nie łamie zapamiętanej komendy."""
        claim = self.claims.get(action["actuator_id"])
        if claim and m.stronger(claim["priority"], action["priority"]) \
                and not compatible(claim["value"], action["value"]):
            return
        code = self.execute({**action, "reason": action["reason"] + " (bez koordynatora)"}, self.claims)
        if code:
            self._refuse(action)

    def _refuse(self, action, conflict=None):
        """Ta sama propozycja wraca najwcześniej po reject_backoff_ticks, a gdy przegrała z ustaleniem,
        które wygasa szybciej (komfort, oszczędzanie), to od razu po jego terminie."""
        wait = self.d["reject_backoff_ticks"]
        if conflict:
            wait = min(wait, self.p["coordinator"]["claim_ttl_ticks"].get(conflict.get("priority"), wait))
        self.refused[action["actuator_id"]] = (action["value"], action["priority"], self.now + wait)

    def _redo_claims(self, tick):
        """Komenda domownika, której nie udało się wykonać: ponawiamy, jeśli nadal obowiązuje."""
        for actuator_id, when in list(self.redo.items()):
            if tick < when:
                continue
            del self.redo[actuator_id]
            claim = self.claims.get(actuator_id)
            if claim:
                self.execute({"actuator_id": actuator_id, "value": claim["value"], "priority": claim["priority"],
                              "reason": f"ponowienie: {claim['source']}"}, self.claims)

    # ------------------------------------------------------------------ rozmowy

    def on_message(self, msg):
        content, kind = msg["content"], msg["content"]["type"]
        if kind == "room_state" and content.get("room") in DEVICES["light"]:
            self._on_room_state(content)
        elif kind == "decision":
            self._on_decision_reply(msg)
        elif kind == "settings" and msg["performative"] == "request":
            self._on_settings(msg)
        elif kind == "scene" and content.get("scene") is None:
            self._on_scene_end(content.get("room"))

    def _on_room_state(self, state):
        room = state["room"]
        self.rooms[room] = ({**UNKNOWN_ROOM, **state}, self.now or 0)
        if state.get("window_open"):
            self.window_since.setdefault(room, self.now or 0)
        else:
            self.window_since.pop(room, None)

    def _on_decision_reply(self, msg):
        conv = self.close_conversation(msg)
        if conv is None:
            return  # spóźniona odpowiedź: po terminie agent zdecydował już sam
        if msg["performative"] == "accept":
            # Koordynator zna wszystkie ustalenia i wie, które już odwołano, więc nasza pamięć go nie blokuje.
            action, claim = conv["action"], self.claims.get(conv["action"]["actuator_id"])
            if claim and not compatible(claim["value"], action["value"]):
                del self.claims[action["actuator_id"]]
            if self.execute(action, {}):
                self._refuse(action)
        else:
            self._refuse(conv["action"], msg["content"].get("conflict"))

    def on_timeout(self, conversation_id, conv):
        """Koordynator nie odpowiedział. Wykonujemy propozycję sami, ale tylko gdy nadal jej chcemy."""
        action = conv["action"]
        for wanted in self.wants():
            if wanted["actuator_id"] == action["actuator_id"] and wanted["value"] == action["value"]:
                self._act_alone(wanted)

    def _on_settings(self, msg):
        """Ustawienia z komendy domownika, od koordynatora albo (gdy go nie ma) prosto od agenta komend."""
        content, now = msg["content"], self.now or 0
        actions = content.get("actions")
        if isinstance(actions, list):
            actions = [{**a, "tick": msg["tick"]} if isinstance(a, dict) else a for a in actions]
        claims = {} if msg["sender"] == COORDINATOR else self.claims
        good, bad = self.validator.check_proposal(
            {"actions": actions}, {"now": now, "claims": claims, "rooms": self.known_rooms()})
        accepted, rejected = [], []
        for action, code in bad:
            actuator_id = action.get("actuator_id") if isinstance(action, dict) else None
            rejected.append({"actuator_id": actuator_id, "reason": code})
            if code != "invalid_value:duplicate":
                self._fault(actuator_id, "rejected", code)
        for action in good:
            code = self.execute(action, claims)
            if code:
                rejected.append({"actuator_id": action["actuator_id"], "reason": code})
                continue
            accepted.append(action["actuator_id"])
            ttl = action.get("ttl_ticks")
            if not isinstance(ttl, int) or isinstance(ttl, bool):
                ttl = self.p["coordinator"]["claim_ttl_ticks"][action["priority"]]
            scene = content.get("scene")
            self._claim(action["actuator_id"], action["value"], action["priority"], ttl,
                        f"scena {scene}" if scene else "komenda")
        reason = f"przyjęte: {', '.join(accepted) or 'nic'}"
        if rejected:
            reason += "; odrzucone: " + ", ".join(f"{r['actuator_id']} ({r['reason']})" for r in rejected)
        self.reply(msg, "accept" if accepted else "reject",
                   {"type": "settings_result", "accepted": accepted, "rejected": rejected}, reason)

    def _claim(self, actuator_id, value, priority, ttl, source):
        self.claims[actuator_id] = {"value": value, "priority": priority,
                                    "until_tick": (self.now or 0) + ttl, "source": source}

    def _on_scene_end(self, room):
        """Koniec sceny w pokoju (None: w całym domu). Automat może od razu wrócić do swoich propozycji."""
        for actuator_id in self.actuators:
            if room in (None, split_actuator(actuator_id)[1]):
                self.refused.pop(actuator_id, None)
                if self.claims.get(actuator_id, {}).get("source", "").startswith("scena "):
                    del self.claims[actuator_id]

    def on_peer(self, agent_id, status):
        """Koordynator po restarcie nic nie pamięta, więc oddajemy mu ustalenia i awarie."""
        if agent_id != COORDINATOR or status != "online":
            return
        if self.claims:
            self.send("inform", COORDINATOR,
                      {"type": "claims", "claims": [{"actuator_id": a, **c} for a, c in self.claims.items()]},
                      "ustalenia zapamiętane podczas nieobecności koordynatora")
        for actuator_id, fault in self.faults.items():
            self._inform_fault(actuator_id, fault["status"], fault["detail"])

    # ------------------------------------------------------------------ wykonanie

    def execute(self, action, claims, tries=0, clamped=False):
        """Jedyne miejsce, z którego wychodzą rozkazy. Zwraca None (przyjęte) albo kod odrzucenia.

        claims: ustalenia, których akcja nie może złamać. tries: ile razy już ponawialiśmy ten rozkaz."""
        now, actuator_id = self.now or 0, action["actuator_id"]
        action = {**action, "tick": now}
        ok, code = self.validator.check_action(action, {"now": now, "claims": claims, "rooms": self.known_rooms()})
        if ok and actuator_id not in self.actuators:
            ok, code = False, f"no_such_device:{actuator_id}"  # jest w domu, ale steruje nim inny agent
        if not ok:
            self._fault(actuator_id, "rejected", code)
            return code
        value = action["value"]
        if value in self.banned.get(actuator_id, []):
            return f"already_rejected:{actuator_id}"
        if now < self.blocked.get(actuator_id, now):
            return f"actuator_stuck:{actuator_id}"
        order = self.pending.get(actuator_id)
        if tries == 0 and (order["value"] == value if order else self._already(action)):
            return None
        if self.faults.get(actuator_id, {}).get("status") == "stuck":
            tries = self.d["max_retries"]  # po przerwie tylko jedna próba
        self.publish_action(actuator_id, value, action["reason"])
        self.pending[actuator_id] = {**action, "ack_tick": None, "tries": tries, "clamped": clamped}
        return None

    def _already(self, action):
        """Czy urządzenie jest już w żądanym stanie. Przy komendzie nie ufamy staremu potwierdzeniu:
        powtórzony rozkaz nie szkodzi, a pominięty zostawiłby domownika bez reakcji."""
        known, tick = self.known.get(action["actuator_id"], (None, None))
        if known is None or not meets(known, action["value"]):
            return False
        return action["priority"] != "command" or self.now - tick <= self.d["room_state_stale_ticks"]

    def on_ack(self, actuator_id, data):
        order = self.pending.get(actuator_id)
        if order is None or data.get("request_tick") != order["tick"]:
            return
        if data.get("accepted"):
            order["ack_tick"] = done = data.get("tick", self.now)
            known = self.known.get(actuator_id, (None, None))[0]
            self.known[actuator_id] = (self._merge(known, order["value"]), done)
            return
        del self.pending[actuator_id]
        reason = str(data.get("reason"))
        code = reason.split(":")[0]
        if code == "stale_command":
            # Dane, na których oparliśmy decyzję, są stare. Własną decyzję polityka podejmie od nowa
            # w następnym kroku decyzyjnym, a komendę domownika ponawiamy, jeśli nadal obowiązuje.
            self.redo[actuator_id] = self.now or 0
            return
        self.banned.setdefault(actuator_id, []).append(order["value"])
        claim = self.claims.get(actuator_id)
        ours = claim is not None and claim["value"] == order["value"]
        fixed = self.validator.clamp(actuator_id, order["value"])
        if code == "out_of_range" and not order["clamped"] and fixed != order["value"]:
            if ours:
                claim["value"] = fixed
            self.execute({**order, "value": fixed, "reason": order["reason"] + " (przycięte do zakresu)"},
                         self.claims if ours else {}, clamped=True)
            return
        if ours:
            del self.claims[actuator_id]  # tej wartości nie da się ustawić, więc nie ma czego pilnować
        self._fault(actuator_id, "rejected", reason)

    # ------------------------------------------------------------------ potwierdzenia i awarie

    def on_sensor(self, kind, room, value, tick):
        actuator_id = f"{self.kind}_{room}"
        if kind != CONFIRM_SENSOR[self.kind] or actuator_id not in self.actuators:
            return
        before, since = self.known.get(actuator_id, (None, None))
        if since is not None and tick < since:
            return  # pomiar sprzed wykonania rozkazu albo spóźniony
        if self.kind in LEVEL:
            value = {"on": True, LEVEL[self.kind]: value} if value else {"on": False}
        self.known[actuator_id] = (self._merge(before, value), tick)
        order = self.pending.get(actuator_id)
        if order is None:
            if before is not None and not meets(before, value):
                self.on_changed_by_hand(actuator_id, value)
        elif order["ack_tick"] is not None:
            if meets(self.known[actuator_id][0], order["value"]):
                self._confirmed(actuator_id)
            elif tick >= order["ack_tick"] + self.d["confirm_ticks"]:
                self._not_working(actuator_id, order)

    def on_changed_by_hand(self, actuator_id, value):
        """Stan zmienił się bez rozkazu agenta. Światło domownicy zapalają ciągle, więc zwykle nic nie robimy."""

    def _confirmed(self, actuator_id):
        del self.pending[actuator_id]
        self.blocked.pop(actuator_id, None)
        if self.faults.pop(actuator_id, None):
            self._inform_fault(actuator_id, "ok", "urządzenie znowu działa")

    def _not_working(self, actuator_id, order):
        """Symulator przyjął rozkaz, a urządzenie stoi. Ponawiamy max_retries razy, potem ogłaszamy awarię."""
        del self.pending[actuator_id]
        if order["tries"] < self.d["max_retries"]:
            self.execute({**order, "reason": order["reason"].removesuffix(" (ponowienie)") + " (ponowienie)"},
                         {}, tries=order["tries"] + 1)
            return
        self.blocked[actuator_id] = self.redo[actuator_id] = self.now + self.d["fault_backoff_ticks"]
        self._fault(actuator_id, "stuck", "przyjmuje rozkazy, ale czujnik potwierdzenia nie pokazuje zmiany")

    def _fault(self, actuator_id, status, detail):
        """Zapamiętuje i zgłasza problem z urządzeniem. O tym samym problemie mówimy raz."""
        fault, old = {"status": status, "detail": detail}, self.faults.get(actuator_id)
        if actuator_id not in self.actuators or fault == old or (old and old["status"] == "stuck"):
            return
        self.faults[actuator_id] = fault
        self._inform_fault(actuator_id, status, detail)

    def _inform_fault(self, actuator_id, status, detail):
        if self.alive(COORDINATOR):
            self.send("inform", COORDINATOR, {"type": "device_fault", "actuator_id": actuator_id,
                                              "status": status, "detail": detail}, f"{actuator_id}: {detail}")


class LightAgent(DeviceAgent):
    kind = "light"


class BlindsAgent(DeviceAgent):
    kind = "blinds"


class AudioAgent(DeviceAgent):
    kind = "audio"


class HeatingAgent(DeviceAgent):
    kind = "thermostat"

    def on_changed_by_hand(self, actuator_id, value):
        """Domownik sam przestawił termostat. To taka sama prośba jak komenda, więc automat ma ją uszanować."""
        ttl = self.p["heating"]["manual_hold_ticks"]
        self._claim(actuator_id, value, "command", ttl, "domownik zmienił nastawę ręcznie")
        if self.alive(COORDINATOR):
            self.send("inform", COORDINATOR, {"type": "manual_change", "actuator_id": actuator_id, "value": value,
                                              "ttl_ticks": ttl},
                      f"domownik ustawił {value} °C")


AGENTS = {DEVICE_AGENT[cls.kind]: cls for cls in (LightAgent, BlindsAgent, HeatingAgent, AudioAgent)}
