"""Agent pokoju: zamienia surowe odczyty na przekonania o pokoju i ogłasza je wszystkim (room_state).

Niczym nie steruje. Reszta agentów nie czyta czujników tego pokoju, tylko room_state, więc szum i awarie
czujników są obsłużone w jednym miejscu.
"""
from mas import messages as m
from mas.base import Agent
from mas.beliefs import (EMPTY, MOVIE, UNKNOWN, HallBelief, NoisyBelief, OccupancyBelief, SensorBelief,
                         TempBelief, is_night, room_mode)
from mas.house import HALL, ROOMS

# drzwi i okna odzywają się co ok. offline_ticks kroków, więc milczą dopiero po trzech takich okresach
CONTACT_PERIODS = 3


def decimal(x, digits):
    """Liczba po polsku: 0.97 -> '0,97'."""
    return f"{x:.{digits}f}".replace(".", ",")


class RoomAgent(Agent):
    role = "room_agent"

    def __init__(self, room, cfg):
        if room not in ROOMS:
            raise ValueError(f"nieznany pokój: {room}")
        self.room = room
        super().__init__(f"room_agent_{room}", cfg)

    def reset(self):
        p = self.p["beliefs"]
        self.b = p
        self.night = self.p["night_rooms"].get(self.room)
        self.occupancy = HallBelief(p) if self.room == HALL else OccupancyBelief(p)
        self.sensors = {"temp": TempBelief(p), "motion": SensorBelief(p), "lux": NoisyBelief(p),
                        "door": SensorBelief(p), "window": SensorBelief(p)}
        self.scene = None         # scena ogłoszona przez koordynatora w tym pokoju
        self.last_motion = None   # krok ostatniego wykrytego ruchu
        self.empty_since = None   # krok, w którym uznaliśmy pokój za pusty
        self.sent = None          # ostatnio wysłany room_state
        self.sent_tick = None

    def extra_subscriptions(self):
        sensors = {f"{kind}_{self.room}" for kind in ("temp", "motion", "lux", "door", "window")}
        return [(m.sensor_topic(sid), 0) for sid in sorted(sensors | {f"motion_{HALL}"})]

    # --- wejście ---

    def on_sensor(self, kind, room, value, tick):
        if kind == "motion" and room == HALL:
            self.occupancy.hall[tick] = value
        if room != self.room or kind not in self.sensors:
            return
        self.sensors[kind].add(value, tick, self.now)
        if kind == "motion":
            self.occupancy.motion[tick] = value  # także spóźniony odczyt: filtr wstawi go w jego krok
            if value and (self.last_motion is None or tick > self.last_motion):
                self.last_motion = tick

    def on_message(self, msg):
        content = msg["content"]
        if content["type"] == "scene" and content.get("room") in (self.room, None):
            self.scene = content.get("scene")

    # --- co krok ---

    def on_tick(self, tick):
        state = self._believe(tick)
        if self._changed(state):
            self._inform(state, tick)
        self.state = state

    def on_decision(self, tick):
        if self.sent_tick != tick:  # bicie serca: reszta wie, że agent pokoju żyje
            self._inform(self.state, tick)

    def _motion_rate(self):
        """Jak często osoba w tym pokoju uruchamia teraz czujnik ruchu (śpiąca i oglądająca film rzadziej)."""
        if self.occupancy.mode != EMPTY:
            if self.scene == MOVIE:
                return self.b["motion_if_movie"]
            if is_night(self.minute_of_day(), self.night):
                return self.b["motion_if_sleeping"]
        return self.b["motion_if_occupied"]

    def _believe(self, now):
        motion, temp, lux = self.sensors["motion"], self.sensors["temp"], self.sensors["lux"]
        motion_status = motion.status(now)
        # Liczymy tylko do kroku, z którego odczyty powinny już być. Przy stałym opóźnieniu wiemy o pokoju
        # kilka kroków później, ale nie tracimy pewności przez odczyty, które dopiero przyjdą.
        p = self.occupancy.update(now - 1 - motion.delay(), self._motion_rate())
        base = self.occupancy.decide(p, known=motion.last is not None and motion_status != "offline")
        if base != EMPTY:
            self.empty_since = None
        elif self.empty_since is None:
            self.empty_since = now
        if base == EMPTY and not self.alive("coordinator"):
            self.scene = None  # nikt już nie ogłosi końca sceny, a widzowie wyszli
        temp_c = temp.value()
        return {"type": "room_state", "room": self.room,
                "mode": room_mode(base, self.minute_of_day(), self.scene, self.night),
                "p_occupied": round(p, 3),
                "empty_ticks": now - self.empty_since if base == EMPTY else 0,
                "temp_c": None if temp_c is None else round(temp_c, 2),
                "temp_status": temp.status(now), "temp_age": temp.age(now),
                "motion_status": motion_status,
                "lux": lux.value(), "lux_status": lux.status(now),
                "window_open": self._contact("window", now), "door_open": self._contact("door", now)}

    def _contact(self, kind, now):
        """True/False albo None, gdy czujnika nie ma albo milczy od dawna."""
        belief = self.sensors[kind]
        silent = belief.silence(now) > CONTACT_PERIODS * self.b["offline_ticks"]
        return None if belief.last is None or silent else bool(belief.value())

    def _changed(self, state):
        old = self.sent
        if old is None or any(old[key] != state[key] for key in
                              ("mode", "temp_status", "motion_status", "lux_status", "window_open")):
            return True
        if old["temp_c"] is None or state["temp_c"] is None:
            return old["temp_c"] != state["temp_c"]
        return abs(old["temp_c"] - state["temp_c"]) >= self.b["inform_temp_change_c"]

    def _inform(self, state, tick):
        self.sent, self.sent_tick = state, tick
        self.send("inform", m.ALL, state, self._explain(state, tick))

    def _explain(self, state, now):
        motion = self.sensors["motion"]
        if state["motion_status"] == "offline":
            return f"czujnik ruchu milczy od {motion.silence(now)} min"
        if motion.last is None:
            return "brak odczytów ruchu"
        text = "bez ruchu od początku" if self.last_motion is None else f"ruch {now - self.last_motion} min temu"
        text += f", p={decimal(state['p_occupied'], 2)}"
        if state["mode"] == UNKNOWN:
            text += ", za mało danych, żeby rozstrzygnąć"
        if state["temp_status"] == "frozen":
            text += ", czujnik temperatury się zaciął"
        elif state["temp_status"] == "offline":
            text += ", czujnik temperatury milczy"
        return text
