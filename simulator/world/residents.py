"""Mieszkańcy (sekcja 6 specyfikacji): plan dnia, ruch po domu, preferencje i ręczne działania.

Mieszkańcy zmieniają stan świata bezpośrednio (nie przez MQTT). Agenci widzą skutek tylko przez czujniki.

Powtarzalność: każda osoba w każdym kroku losuje zawsze ten sam zestaw liczb (DRAWS),
nawet jeśli części z nich nie użyje. Dzięki temu akcje agentów (np. zapalone światło,
inna temperatura) nie przesuwają losowań i mieszkańcy zachowują się tak samo.
"""
from clock import hhmm_to_minutes

OUTSIDE = "outside"
DRAWS = ("move", "room", "active", "door_from", "door_to",
         "thermostat", "window", "window_ticks", "light_on", "light_off")


def pick_room(rooms, u):
    """Losuje pokój z rozkładu {pokój: prawdopodobieństwo} jedną liczbą u z [0, 1)."""
    total = 0.0
    for room_id, p in rooms.items():
        total += p
        if u < total:
            return room_id
    return room_id  # u bardzo bliskie 1 przy zaokrągleniach


class Residents:
    def __init__(self, world, rng):
        self.world = world
        self.rng = rng
        self.house = world.house
        self.behavior = world.house["behavior"]
        self.people = {r["id"]: r for r in world.house["residents"]}
        self.hall = world.house["hall"]

        self.day = None
        self.shift_min = {}       # przesunięcie planu dnia na dziś [min], osobno dla każdej osoby
        self.overrides = {}       # wymuszona aktywność ze scenariusza: id -> {activity, rooms, until_tick}
        self.uncomfortable = {rid: 0 for rid in self.people}   # ile kroków z rzędu za zimno/za ciepło
        self.doors_to_close = []  # drzwi otwarte przy przejściu, zamykane w następnym kroku
        self.open_windows = {}    # pokój -> (kto otworzył, krok zamknięcia)
        self.transit_hall = False # czy w tym kroku ktoś przeszedł przez korytarz

        # Start przebiegu: każdy jest od razu tam, gdzie wskazuje plan (bez przechodzenia przez drzwi).
        self.new_day_if_needed()
        for rid in self.people:
            activity, rooms = self.current_block(rid)
            location = pick_room(rooms, self.rng.random()) if activity != "away" else OUTSIDE
            self.world.residents[rid].update({"location": location, "activity": activity})
            if location != OUTSIDE:
                self.world.rooms[location]["occupants"].append(rid)
        for rid in self.people:
            self.world.residents[rid]["pref_now_c"] = self.pref_now(rid)

        # Kto na starcie nie śpi i jest w ciemnym pokoju, ma już zapalone światło.
        # Na starcie nie ma jeszcze prawdziwych wartości lux, więc sim.py liczy je przed utworzeniem mieszkańców.
        for room in self.world.rooms.values():
            awake = [r for r in room["occupants"] if self.world.residents[r]["activity"] != "sleep"]
            if awake and room["lux"] < self.behavior["light_on_below_lux"]:
                room["lamp"]["on"] = True
                room["lamp"]["brightness"] = self.behavior["light_on_brightness"]

    # --- plan dnia ---

    def new_day_if_needed(self):
        """Raz na dobę (i na starcie) każda osoba losuje przesunięcie swojego planu."""
        today = self.world.clock.sim_time.date()
        if today != self.day:
            self.day = today
            for rid in self.people:
                self.shift_min[rid] = self.rng.gauss(0, self.behavior["day_shift_sd_min"])

    def set_override(self, rid, activity, room, duration_ticks):
        """Zdarzenia scenariusza set_activity / override_schedule."""
        self.overrides[rid] = {
            "activity": activity,
            "rooms": {room: 1.0} if room else {},
            "until_tick": self.world.clock.tick + duration_ticks,
        }

    def current_block(self, rid):
        """Zwraca (aktywność, rozkład pokoi) dla osoby w tej chwili."""
        override = self.overrides.get(rid)
        if override and self.world.clock.tick < override["until_tick"]:
            return override["activity"], override["rooms"]
        self.overrides.pop(rid, None)

        # Przesunięcie o +10 min znaczy, że wszystko dzieje się 10 min później,
        # więc szukamy bloku dla godziny o 10 min wcześniejszej.
        minute = (self.world.clock.minute_of_day() - self.shift_min[rid]) % (24 * 60)
        for block in self.people[rid]["schedule"][self.world.clock.day_type()]:
            if hhmm_to_minutes(block["from"]) <= minute < hhmm_to_minutes(block["to"]):
                return block["activity"], block["rooms"]
        raise RuntimeError(f"{rid}: brak bloku planu dla minuty {minute}")  # config.py tego pilnuje

    def pref_now(self, rid):
        """Preferowana temperatura teraz: dzień, wieczór albo noc (godziny z behavior.pref_periods)."""
        minute = self.world.clock.minute_of_day()
        for period, (start, end) in self.behavior["pref_periods"].items():
            start, end = hhmm_to_minutes(start), hhmm_to_minutes(end)
            inside = start <= minute < end if start < end else (minute >= start or minute < end)
            if inside:
                return self.people[rid]["pref_temp_c"][period]
        raise RuntimeError("pref_periods nie pokrywają całej doby")

    # --- drzwi i przejścia ---

    def pass_door(self, door_room, u):
        """Przejście przez drzwi door_<door_room>. Zamknięte otwierają się na ten krok,
        a w następnym się zamykają (chyba że ktoś zostawi je otwarte). Drzwi wejściowe zawsze się zamykają."""
        room = self.world.rooms[door_room]
        if room["door_open"]:
            return
        room["door_open"] = True
        if door_room == self.hall or u >= self.behavior["door_stay_open_prob"]:
            self.doors_to_close.append(door_room)

    def move(self, rid, src, dst, d):
        """Przejście src -> dst przez korytarz. src/dst może być 'outside'. Zwraca działania na światło."""
        actions = []
        rooms = self.world.rooms
        # drzwi po drodze: drzwi pokoju źródłowego, drzwi wejściowe (gdy wychodzi lub wraca), drzwi pokoju docelowego
        if src not in (OUTSIDE, self.hall):
            self.pass_door(src, d["door_from"])
        if OUTSIDE in (src, dst):
            self.pass_door(self.hall, 0.0)
        if dst not in (OUTSIDE, self.hall):
            self.pass_door(dst, d["door_to"])
        if self.hall not in (src, dst):
            self.transit_hall = True  # przechodzący przez korytarz uruchamia tam czujnik ruchu

        if src != OUTSIDE:
            rooms[src]["occupants"].remove(rid)
            lamp = rooms[src]["lamp"]
            # ostatnia osoba wychodząca czasem wyłącza światło, a czasem zapomina
            if not rooms[src]["occupants"] and lamp["on"] and d["light_off"] < self.behavior["light_off_prob"]:
                lamp["on"] = False
                actions.append(self.action(rid, f"light_{src}", {"on": False}, "light_off"))
        if dst != OUTSIDE:
            rooms[dst]["occupants"].append(rid)
            lamp = rooms[dst]["lamp"]
            # wchodząc do ciemnego pokoju zwykle zapala światło (lux z poprzedniego kroku)
            if (not lamp["on"] and rooms[dst]["lux"] < self.behavior["light_on_below_lux"]
                    and d["light_on"] < self.behavior["light_on_prob"]):
                lamp["on"] = True
                lamp["brightness"] = self.behavior["light_on_brightness"]
                actions.append(self.action(rid, f"light_{dst}",
                                           {"on": True, "brightness": lamp["brightness"]}, "light_on"))
        self.world.residents[rid]["location"] = dst
        return actions

    @staticmethod
    def action(rid, target, value, cause):
        return {"resident": rid, "target": target, "value": value, "cause": cause}

    # --- krok ---

    def step(self):
        """Jeden krok wszystkich mieszkańców. Zwraca listę działań do logu (resident_action)."""
        actions = []
        tick = self.world.clock.tick
        self.new_day_if_needed()
        self.transit_hall = False

        # drzwi otwarte w poprzednim kroku się zamykają
        for door_room in self.doors_to_close:
            self.world.rooms[door_room]["door_open"] = False
        self.doors_to_close = []

        # okna otwarte na określony czas się zamykają
        for room_id, (rid, close_tick) in list(self.open_windows.items()):
            if tick >= close_tick:
                self.world.rooms[room_id]["window_open"] = False
                del self.open_windows[room_id]
                actions.append(self.action(rid, f"window_{room_id}", False, "window"))

        for rid in self.people:  # zawsze w tej samej kolejności (z house.json)
            d = {name: self.rng.random() for name in DRAWS}
            actions += self.step_person(rid, d)

        for room in self.world.rooms.values():
            room["motion_true"] = any(self.world.residents[r]["active"] for r in room["occupants"])
        if self.transit_hall:
            self.world.rooms[self.hall]["motion_true"] = True
        return actions

    def step_person(self, rid, d):
        state = self.world.residents[rid]
        activity, rooms = self.current_block(rid)
        params = self.house["activity_params"][activity]
        state["activity"] = activity
        state["pref_now_c"] = self.pref_now(rid)
        location = state["location"]
        actions = []

        # Ruch (sekcja 6.2)
        moved = False
        if activity == "away":
            if location != OUTSIDE:
                actions += self.move(rid, location, OUTSIDE, d)    # 1. wychodzi z domu
        elif location == OUTSIDE:
            actions += self.move(rid, OUTSIDE, pick_room(rooms, d["room"]), d)   # 2. wraca
            moved = True
        elif location not in rooms or d["move"] < params["move_prob"]:
            target = pick_room(rooms, d["room"])                   # 3. zły pokój albo 4. zmiana z move_prob
            if target != location:
                actions += self.move(rid, location, target, d)
                moved = True

        location = state["location"]
        if location == OUTSIDE:
            state["active"] = False
            self.uncomfortable[rid] = 0
            return actions
        state["active"] = moved or d["active"] < params["active_prob"]

        # Ręczne działania (sekcja 6.3)
        room = self.world.rooms[location]
        pref = state["pref_now_c"]
        b = self.behavior

        # termostat: za zimno lub za ciepło przez dłuższy czas -> czasem ustawia swoją temperaturę.
        # Dyskomfort liczy się w każdym pokoju, ale nastawę można zmienić tylko tam, gdzie jest termostat.
        if abs(room["temp_c"] - pref) > b["thermostat_diff_c"]:
            self.uncomfortable[rid] += 1
        else:
            self.uncomfortable[rid] = 0
        if (room["setpoint_c"] is not None and room["setpoint_c"] != pref
                and self.uncomfortable[rid] >= b["thermostat_patience_ticks"]
                and d["thermostat"] < b["thermostat_prob"]):
            room["setpoint_c"] = pref
            self.uncomfortable[rid] = 0
            actions.append(self.action(rid, f"thermostat_{location}", pref, "thermostat_override"))

        # okno: za ciepło -> czasem otwiera na 10-20 kroków
        if (room["window_open"] is False and room["temp_c"] > pref + b["window_too_warm_c"]
                and d["window"] < b["window_prob"]):
            low, high = b["window_open_ticks"]
            duration = low + int(d["window_ticks"] * (high - low + 1))
            room["window_open"] = True
            self.open_windows[location] = (rid, self.world.clock.tick + duration)
            actions.append(self.action(rid, f"window_{location}", True, "window"))
        return actions
