"""Koordynator: rozwija komendy na ustawienia, rozstrzyga konflikty i pamięta, co obowiązuje.

Ustalenie (claim) to wartość urządzenia z priorytetem i terminem. Scena filmowa zostawia ustalenia
„command” na światło, rolety i dźwięk, więc późniejsza propozycja „za ciemno, rozjaśnij” (comfort) przegrywa.

Podział pracy z polityką (policies/coordinator_rules.py, w fazie 4 LLM): polityka mówi, jakie wartości
ustawić. Terminy, rozmowy, priorytety i walidator są tutaj, więc polityka nie może ich obejść.
"""
from mas import messages as m
from mas.base import Agent
from mas.house import CONFIRM_SENSOR, DEVICES, ROOMS, split_actuator
from mas.policies import make_policy
from mas.policies.coordinator_rules import (common_scene, intent_rooms, load_file, settings_by_agent,
                                            valid_intent)
from mas.safety import SafetyValidator, compatible

LEVEL = {"light": "brightness", "audio": "volume"}
KIND_OF_SENSOR = {sensor: kind for kind, sensor in CONFIRM_SENSOR.items()}


class KnownDevices:
    """Ostatni znany stan urządzeń. Potrzebny do poleceń względnych („jaśniej”: ale od ilu procent?).

    Wartość pochodzi z przyjętego rozkazu albo z czujnika potwierdzenia, bo domownik może zapalić
    światło sam i żaden agent o tym nie powie."""

    def __init__(self, settle_ticks):
        self.settle_ticks = settle_ticks  # tyle kroków po rozkazie czujnik może jeszcze pokazywać stary stan
        self.items = {f"{kind}_{room}": {"value": None, "status": "ok"}
                      for kind in DEVICES for room in DEVICES[kind]}
        self.ordered = {}                 # actuator_id -> krok ostatniego przyjętego rozkazu

    @staticmethod
    def subscriptions():
        return [(m.sensor_topic(f"{CONFIRM_SENSOR[kind]}_{room}"), 0)
                for kind in DEVICES for room in DEVICES[kind]]

    def on_sensor(self, sensor_kind, room, value, tick):
        kind = KIND_OF_SENSOR.get(sensor_kind)
        actuator_id = f"{kind}_{room}"
        if actuator_id not in self.items:
            return
        if actuator_id in self.ordered and tick < self.ordered[actuator_id] + self.settle_ticks:
            return
        if kind in LEVEL:
            value = {"on": True, LEVEL[kind]: value} if value else {"on": False}
        self._set(actuator_id, value)

    def on_order(self, actuator_id, value, now):
        self.ordered[actuator_id] = now
        self._set(actuator_id, value)

    def _set(self, actuator_id, value):
        item = self.items[actuator_id]
        if isinstance(value, dict) and isinstance(item["value"], dict):
            value = {**item["value"], **value}  # rozkaz może zmieniać tylko część pól
        item["value"] = value


class Coordinator(Agent):
    role = "coordinator"

    def __init__(self, cfg, agent_id="coordinator"):
        self.policy = make_policy("coordinator", cfg)
        self.validator = SafetyValidator(cfg)
        self.scene_defs = load_file(cfg, "scenes_file")
        super().__init__(agent_id, cfg)

    def reset(self):
        self.c = self.p["coordinator"]
        self.rooms = {}        # pokój -> ostatni room_state
        self.heard = {}        # pokój -> krok odbioru room_state
        self.claims = {}       # actuator_id -> {value, priority, until_tick, source, reason, scene}
        self.scenes = {}       # pokój -> {scene, until_tick, start, text, seen_empty}
        self.scene_ended = {}  # pokój -> krok, w którym skończyliśmy scenę
        self.proposals = []    # propozycje czekające na rozstrzygnięcie
        self.pending = {}      # conversation_id -> komenda, która czeka na odpowiedzi agentów urządzeń
        self.devices = KnownDevices(self.p["device"]["confirm_ticks"])

    def extra_subscriptions(self):
        return KnownDevices.subscriptions()

    # --- wejście ---

    def on_sensor(self, kind, room, value, tick):
        self.devices.on_sensor(kind, room, value, tick)

    def on_message(self, msg):
        handler = {"room_state": self._on_room_state, "intent": self._on_intent, "proposal": self._on_proposal,
                   "settings_result": self._on_settings_result, "device_fault": self._on_device_fault,
                   "manual_change": self._on_manual_change,
                   "claims": self._on_claims}.get(msg["content"]["type"])
        if handler:
            handler(msg, msg["content"])

    def on_tick(self, tick):
        self.claims = {a: c for a, c in self.claims.items() if c["until_tick"] >= tick}
        self._end_old_scenes(tick)
        due = [p for p in self.proposals if tick >= p["tick"] + self.c["collect_ticks"]]
        if due:
            self.proposals = [p for p in self.proposals if p not in due]
            self._decide_proposals(due)

    def on_peer(self, agent_id, status):
        if status == "offline":  # broker ogłosił śmierć agenta, nie ma na co czekać do terminu
            for key, conv in list(self.conversations.items()):
                if conv["receiver"] == agent_id:
                    del self.conversations[key]
                    self.on_timeout(key[0], conv)

    # --- wiedza o domu ---

    def _on_room_state(self, msg, state):
        room = state.get("room")
        if room not in ROOMS:
            return
        # zaraz po starcie w połowie przebiegu nie znamy jeszcze kroku z zegara, stąd krok z wiadomości
        self.rooms[room], self.heard[room] = state, msg["tick"] if self.now is None else self.now
        just_ended = msg["tick"] <= self.scene_ended.get(room, -2) + 1  # pokój mógł jeszcze nie wiedzieć
        if state.get("mode") == "MOVIE" and room not in self.scenes and not just_ended:
            self._recover_movie(room)

    def _recover_movie(self, room):
        """Koordynator wstał w trakcie filmu. Pokój pamięta scenę, a jej termin znają ustalenia od agentów
        urządzeń. Gdy ustaleń nie ma, scena skończy się w następnym kroku i wszyscy się o tym dowiedzą."""
        own = [c for a, c in self.claims.items()
               if split_actuator(a)[1] == room and c["priority"] == "command"]
        self.scenes[room] = {"scene": "MOVIE", "start": self.now or 0, "text": "", "seen_empty": False,
                             "until_tick": max([c["until_tick"] for c in own], default=self.now or 0)}
        for claim in own:
            claim["scene"] = "MOVIE"

    def _known_rooms(self):
        """room_state pokoi. Stan stary albo od martwego agenta ma tryb UNKNOWN, bo mógł się zmienić."""
        out = {}
        for room, state in self.rooms.items():
            old = (self.now or 0) - self.heard[room] > self.p["device"]["room_state_stale_ticks"]
            out[room] = {**state, "mode": "UNKNOWN"} if old or not self.alive(f"room_agent_{room}") else state
        return out

    def _on_device_fault(self, msg, content):
        item = self.devices.items.get(content.get("actuator_id"))
        if item is None or content.get("status") not in ("ok", "stuck", "rejected"):
            return
        before, item["status"] = item["status"], content["status"]
        if before != item["status"] and "stuck" in (before, item["status"]):
            self._adjust_scene(split_actuator(content["actuator_id"])[1])

    def _on_manual_change(self, msg, content):
        actuator_id, ttl = content.get("actuator_id"), content.get("ttl_ticks")
        if actuator_id in self.devices.items and isinstance(ttl, int):
            self.devices.on_order(actuator_id, content.get("value"), self.now or 0)
            self._claim(actuator_id, content.get("value"), "command", ttl, "ręczna zmiana domownika",
                        msg["reason"])

    def _on_claims(self, msg, content):
        """Po powrocie koordynatora agenci urządzeń oddają mu ustalenia, które zapamiętali."""
        for claim in content.get("claims") or []:
            actuator_id, priority = claim.get("actuator_id"), claim.get("priority")
            if actuator_id not in self.devices.items or priority not in m.PRIORITIES:
                continue
            left = claim.get("until_tick", 0) - (self.now or 0)
            known = self.claims.get(actuator_id)
            if left > 0 and (known is None or m.stronger(priority, known["priority"])):
                self._claim(actuator_id, claim.get("value"), priority, left,
                            claim.get("source") or msg["sender"], "ustalenie sprzed powrotu koordynatora")

    def _claim(self, actuator_id, value, priority, ttl, source, reason, scene=None):
        self.claims[actuator_id] = {"value": value, "priority": priority, "until_tick": (self.now or 0) + ttl,
                                    "source": source, "reason": reason, "scene": scene}

    # --- decyzja: polityka, a po niej zawsze walidator ---

    def _decide(self, proposals=(), command=None):
        """Zwraca (wynik polityki, dobre akcje, [(akcja, kod błędu)])."""
        now, rooms = self.now or 0, self._known_rooms()
        result = self.policy.decide({
            "tick": now, "sim_time": self.sim_time, "rooms": rooms, "claims": dict(self.claims),
            "proposals": [{k: v for k, v in p.items() if k != "tick"} for p in proposals],
            "command": command, "devices": self.devices.items,
            "scenes": {r: {"scene": s["scene"], "until_tick": s["until_tick"]} for r, s in self.scenes.items()}})
        data = result
        if isinstance(result, dict) and isinstance(result.get("actions"), list):
            data = {"actions": self._with_priority(result["actions"], proposals, command, now)}
        good, bad = self.validator.check_proposal(data, {"now": now, "claims": self.claims, "rooms": rooms})
        return result if isinstance(result, dict) else {}, good, bad

    @staticmethod
    def _with_priority(actions, proposals, command, now):
        """Priorytet wynika z tego, kto o akcję prosił, a nie z tego, co napisała polityka."""
        out = []
        for action in actions:
            if isinstance(action, dict):
                asked = [p["priority"] for p in proposals
                         if p["actuator_id"] == action.get("actuator_id") and p["value"] == action.get("value")]
                if not command and not asked:
                    continue  # nikt tego nie proponował, więc nie ma komu odpowiedzieć
                priority = "command" if command else min(asked, key=m.PRIORITIES.index)
                action = {**action, "priority": priority, "tick": now}
            out.append(action)
        return out

    # --- propozycje agentów urządzeń ---

    def _on_proposal(self, msg, content):
        proposal = {"conversation_id": msg["conversation_id"], "sender": msg["sender"],
                    "actuator_id": content.get("actuator_id"), "value": content.get("value"),
                    "priority": content.get("priority"), "reason": msg["reason"], "tick": self.now or 0}
        if proposal["actuator_id"] not in self.devices.items or proposal["priority"] not in m.PRIORITIES:
            self._answer(proposal, False, "propozycja bez poprawnego urządzenia albo priorytetu", None)
        else:
            self.proposals.append(proposal)

    def _decide_proposals(self, batch):
        result, good, bad = self._decide(proposals=batch)
        wins = {a["actuator_id"]: a["value"] for a in good}
        reasons = {r["actuator_id"]: r.get("reason") for r in result.get("rejections") or []
                   if isinstance(r, dict) and isinstance(r.get("actuator_id"), str)}
        reasons.update({a["actuator_id"]: code for a, code in bad
                        if isinstance(a, dict) and isinstance(a.get("actuator_id"), str)})
        answers = []
        for p in batch:  # konflikty liczymy dla całej paczki, zanim przyjęte propozycje zmienią ustalenia
            actuator_id, claim, conflict = p["actuator_id"], self.claims.get(p["actuator_id"]), None
            if claim and not compatible(claim["value"], p["value"]):
                conflict = {k: claim[k] for k in ("priority", "source", "reason")}
            accepted = actuator_id in wins and wins[actuator_id] == p["value"]
            if accepted:
                reason = f"zgoda: {p['reason']}"
            elif actuator_id in wins:
                reason = "przyjęto inną, ważniejszą albo wcześniejszą propozycję dla tego urządzenia"
            else:
                reason = reasons.get(actuator_id) or "propozycja nie pasuje do obecnych ustaleń"
            answers.append((p, accepted, reason, conflict))
        for p, accepted, reason, conflict in answers:
            if accepted:
                claim = self.claims.get(p["actuator_id"])
                if not claim or not m.stronger(claim["priority"], p["priority"]):
                    # zgodna z komendą propozycja nie zastępuje jej słabszym ustaleniem
                    self._claim(p["actuator_id"], p["value"], p["priority"],
                                self.c["claim_ttl_ticks"][p["priority"]], p["sender"], p["reason"])
                self.devices.on_order(p["actuator_id"], p["value"], self.now)
            self._answer(p, accepted, reason, conflict)

    def _answer(self, p, accepted, reason, conflict):
        self.send("accept" if accepted else "reject", p["sender"],
                  {"type": "decision", "actuator_id": p["actuator_id"], "value": p["value"],
                   "priority": p["priority"], "conflict": conflict}, reason, conversation_id=p["conversation_id"])

    # --- komendy ---

    def _on_intent(self, msg, content):
        cid, room, text = msg["conversation_id"], content.get("room"), str(content.get("text") or "")
        intents = content.get("intents")
        intents = [i for i in intents if valid_intent(i, self.scene_defs)] if isinstance(intents, list) else []
        if not intents:
            self._result(msg["sender"], cid, [], [], failed="intencja w nieznanym formacie")
            return
        for intent in intents:
            if intent["intent"] == "release":
                self._release(intent["rooms"], f"komenda „{text}”", cid, commands=True)
        result, good, bad = self._decide(command={"room": room, "text": text, "intents": intents})
        rejected = [{"actuator_id": r.get("actuator_id"), "reason": r.get("reason") or "pominięte"}
                    for r in result.get("rejections") or [] if isinstance(r, dict)]
        rejected += [{"actuator_id": a.get("actuator_id") if isinstance(a, dict) else None, "reason": code}
                     for a, code in bad]
        scene_of = {r: i["scene"] for i in intents if i["intent"] == "scene"
                    for r in intent_rooms(i, self.scene_defs)}
        for action in good:
            self._complete(action, scene_of, text)
        self._start_scenes(scene_of, good, text, cid)
        self._order(cid, good, rejected, room, f"komenda „{text}”", reply_to=msg["sender"])

    def _complete(self, action, scene_of, text):
        """Dopisuje scenę, termin i źródło, gdy polityka podała tylko urządzenie, wartość i powód (LLM)."""
        if "scene" not in action or (action["scene"] is not None and action["scene"] not in self.scene_defs):
            action["scene"] = scene_of.get(split_actuator(action["actuator_id"])[1])
        scene, ttl = action["scene"], action.get("ttl_ticks")
        if isinstance(ttl, bool) or not isinstance(ttl, int) or ttl <= 0:
            action["ttl_ticks"] = (self.scene_defs[scene]["ttl_ticks"] if scene
                                   else self.c["claim_ttl_ticks"]["command"])
        action["source"] = f"scena {scene}" if scene else f"„{text}”"

    def _order(self, cid, actions, rejected, room, why, reply_to):
        """Rozsyła ustawienia, po jednej wiadomości na agenta urządzeń, i zaczyna czekać na odpowiedzi."""
        job = {"reply_to": reply_to, "accepted": [], "rejected": rejected,
               "waiting": {},  # agent -> urządzenia, o które go prosimy
               "before": {a["actuator_id"]: self.claims.get(a["actuator_id"]) for a in actions},
               "values": {a["actuator_id"]: a["value"] for a in actions}}
        self.pending[cid] = job
        for a in actions:
            self._claim(a["actuator_id"], a["value"], "command", a["ttl_ticks"], a["source"], a["reason"],
                        a["scene"])
        scene = common_scene(actions)
        for agent_id, settings in settings_by_agent(actions).items():
            ids = [s["actuator_id"] for s in settings]
            if self.peers.get(agent_id) == "offline":
                self._refuse(job, ids, f"{agent_id} nie działa")
                continue
            job["waiting"][agent_id] = ids
            self.send("request", agent_id,
                      {"type": "settings", "actions": settings, "scene": scene, "room": room},
                      f"scena {scene}, {why}" if scene else why, conversation_id=cid, expect_reply=True)
        self._finish(cid)

    def _on_settings_result(self, msg, content):
        cid, sender = msg["conversation_id"], msg["sender"]
        job = self.pending.get(cid)
        if self.close_conversation(msg) is None or job is None or sender not in job["waiting"]:
            return  # spóźniona odpowiedź: wynik komendy już poszedł
        asked = job["waiting"].pop(sender)
        accepted = [a for a in content.get("accepted") or [] if a in asked]
        reasons = {r.get("actuator_id"): r.get("reason") for r in content.get("rejected") or []
                   if isinstance(r, dict)}
        job["accepted"] += accepted
        for actuator_id in accepted:
            self.devices.on_order(actuator_id, job["values"][actuator_id], self.now or 0)
        for actuator_id in asked:
            if actuator_id not in accepted:
                self._refuse(job, [actuator_id], reasons.get(actuator_id) or msg["reason"])
        self._finish(cid)

    def on_timeout(self, conversation_id, conv):
        job = self.pending.get(conversation_id)
        if job and conv["receiver"] in job["waiting"]:
            self._refuse(job, job["waiting"].pop(conv["receiver"]), f"{conv['receiver']} nie odpowiada")
            self._finish(conversation_id)

    def _refuse(self, job, actuator_ids, reason):
        """Urządzenie nie wykona komendy, więc wraca ustalenie, które obowiązywało przed nią."""
        for actuator_id in actuator_ids:
            job["rejected"].append({"actuator_id": actuator_id, "reason": reason})
            before = job["before"].get(actuator_id)
            if before and before["until_tick"] >= (self.now or 0):
                self.claims[actuator_id] = before
            else:
                self.claims.pop(actuator_id, None)

    def _finish(self, cid):
        job = self.pending[cid]
        if not job["waiting"]:
            del self.pending[cid]
            if job["reply_to"]:
                self._result(job["reply_to"], cid, job["accepted"], job["rejected"])

    def _result(self, receiver, cid, accepted, rejected, failed=None):
        status = "failed" if failed or (rejected and not accepted) else "partial" if rejected else "done"
        reason = failed or {"done": "komenda wykonana", "partial": "część komendy wykonana",
                            "failed": "nie udało się wykonać komendy"}[status]
        if rejected:
            reason += ", odrzucone: " + ", ".join(f"{r['actuator_id']} ({r['reason']})" for r in rejected)
        self.send("inform", receiver, {"type": "command_result", "status": status, "accepted": accepted,
                                       "rejected": rejected}, reason, conversation_id=cid)

    # --- sceny ---

    def _start_scenes(self, scene_of, actions, text, cid):
        touched = {split_actuator(a["actuator_id"])[1] for a in actions if a["scene"]}
        started = {}
        for room, scene in scene_of.items():
            if room not in touched:
                continue  # żadne urządzenie tej sceny nie zadziała
            self._drop_claims(room, lambda c: c["scene"])  # poprzednia scena w tym pokoju przestaje obowiązywać
            self.scenes[room] = {"scene": scene, "start": self.now or 0, "text": text, "seen_empty": False,
                                 "until_tick": (self.now or 0) + self.scene_defs[scene]["ttl_ticks"]}
            started.setdefault(scene, []).append(room)
        for scene, rooms in started.items():
            self._announce(rooms, scene, f"początek sceny {scene}, komenda „{text}”", cid)

    def _announce(self, rooms, scene, reason, cid=None):
        """Scena w całym domu to jedna wiadomość z room: null."""
        for room in [None] if set(rooms) == set(ROOMS) else rooms:
            cid = self.send("inform", m.ALL, {"type": "scene", "room": room, "scene": scene}, reason,
                            conversation_id=cid)

    def _drop_claims(self, room, condition):
        self.claims = {a: c for a, c in self.claims.items() if split_actuator(a)[1] != room or not condition(c)}

    def _release(self, rooms, why, cid=None, commands=False):
        """Koniec sceny. commands: domownik oddał sterowanie, więc znikają wszystkie jego ustalenia."""
        for room in rooms:
            self._drop_claims(room, lambda c: c["scene"] or (commands and c["priority"] == "command"))
            self.scenes.pop(room, None)
            self.scene_ended[room] = self.now or 0
        self._announce(rooms, None, f"koniec sceny: {why}", cid)

    def _end_old_scenes(self, now):
        """Scena kończy się po czasie albo w pustym pokoju, a scena całego domu (AWAY), gdy ktoś wrócił."""
        known = self._known_rooms()
        modes = [s["mode"] for s in known.values() if s.get("mode") not in (None, "UNKNOWN")]
        house_empty = bool(modes) and all(mode == "EMPTY" for mode in modes)
        ended = {}
        for room, scene in self.scenes.items():
            state, why = known.get(room, {}), None
            if now > scene["until_tick"]:
                why = f"minął czas sceny {scene['scene']}"
            elif self.scene_defs[scene["scene"]]["scope"] == "house":
                scene["seen_empty"] = scene["seen_empty"] or house_empty
                if scene["seen_empty"] and modes and not house_empty:
                    why = "ktoś wrócił do domu"
            elif state.get("mode") == "EMPTY":
                # pokój mógł być pusty już przed komendą, dlatego liczymy najwyżej od początku sceny
                empty = min(state.get("empty_ticks") or 0, now - scene["start"])
                if empty >= self.c["release_empty_ticks"]:
                    why = f"pokój pusty od {empty} min"
            if why:
                ended.setdefault(why, []).append(room)
        for why, rooms in ended.items():
            self._release(rooms, why)

    def _adjust_scene(self, room):
        """Urządzenie zacięło się albo wróciło w trakcie sceny: dopasowuje resztę (zacięte rolety to
        ciemniejsze światło). Nie rusza tego, co domownik ustawił w międzyczasie osobną komendą."""
        scene = self.scenes.get(room)
        left = scene["until_tick"] - (self.now or 0) if scene else 0
        if left <= 0:
            return
        name = scene["scene"]
        intent = {"intent": "scene", "scene": name, "room": room}
        _, good, _ = self._decide(command={"room": room, "text": scene["text"], "intents": [intent]})
        changes = []
        for action in good:
            claim = self.claims.get(action["actuator_id"])
            own = claim is None or claim["priority"] != "command" or claim["scene"] == name
            changed = claim is None or claim["value"] != action["value"]
            if split_actuator(action["actuator_id"])[1] == room and own and changed:
                changes.append({**action, "ttl_ticks": left, "scene": name, "source": f"scena {name}"})
        if changes:
            self._order(self.new_conversation(), changes, [], room, "zmienił się stan urządzeń", reply_to=None)
