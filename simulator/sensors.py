"""Czujniki (sekcja 7.1-7.2 specyfikacji): prawdziwa wartość -> zakłócenie -> kolejka opóźnień -> publikacja.

Lista czujników i jednostki są takie jak w contracts/api.md. Czujnik potwierdzenia urządzenia
(rolety, nastawa, audio) i czujnik okna istnieją tylko w pokojach, które mają to urządzenie.

Powtarzalność: w każdym kroku każdy czujnik (w kolejności alfabetycznej) losuje zawsze trzy liczby,
nawet gdy nie jest publikowany. Dzięki temu np. zmiana drzwi albo awaria nie przesuwa innych losowań.
"""

# rodzaj czujnika -> jednostka (jak w kolumnie "Jednostka" w contracts/api.md)
UNITS = {
    "temp": "°C", "motion": "0/1", "lux": "lx", "door": "0/1", "window": "0/1",
    "light_level": "%", "blinds": "%", "setpoint": "°C", "audio_volume": "%",
    "weather_temp_out": "°C", "weather_cloud": "0…1", "weather_rain": "0/1",
    "price_now": "PLN/kWh", "energy_total": "kWh",
}
CONTACTS = ("door", "window")
WEATHER = ("weather_temp_out", "weather_cloud", "weather_rain")


def sensor_list(world):
    """Lista (sensor_id, rodzaj, pokój) posortowana po sensor_id."""
    out = []
    for room_id in world.rooms:
        kinds = ["temp", "motion", "lux", "door", "light_level"]
        if world.has_device(room_id, "window"):
            kinds.append("window")
        if world.has_device(room_id, "blinds"):
            kinds.append("blinds")
        if world.has_device(room_id, "thermostat"):
            kinds.append("setpoint")
        if world.has_device(room_id, "speaker"):
            kinds.append("audio_volume")
        out += [(f"{kind}_{room_id}", kind, room_id) for kind in kinds]
    out += [(kind, kind, None) for kind in WEATHER + ("price_now", "energy_total")]
    return sorted(out)


class Sensors:
    def __init__(self, world, sim_cfg, scenario, rng, faults):
        self.world = world
        self.noise = sim_cfg["noise"]
        self.weather_every = sim_cfg["weather_update_ticks"]
        self.heartbeat_every = sim_cfg["contact_heartbeat_ticks"]
        self.rng = rng
        self.faults = faults
        self.sensors = sensor_list(world)
        self.sensor_delay = scenario.get("sensor_delay", {})  # opóźnienia wybranych czujników ze scenariusza
        self.queue = []          # (krok publikacji, rekord) w kolejności dodania (FIFO)
        self.last_true = {}      # ostatnia prawdziwa wartość czujników drzwi/okien (wykrycie zmiany)
        self.last_measured = {}  # ostatni odczyt (do awarii sensor_freeze)
        self.frozen = {}         # sensor_id -> wartość zamrożona na czas awarii

    def true_value(self, kind, room_id):
        w = self.world
        if room_id is None:
            return {
                "weather_temp_out": w.weather["t_out_c"],
                "weather_cloud": w.weather["cloud"],
                "weather_rain": w.weather["rain"],
                "price_now": w.price_pln_kwh,
                "energy_total": w.energy_total_kwh,
            }[kind]
        room = w.rooms[room_id]
        if kind == "temp":
            return room["temp_c"]
        if kind == "motion":
            return int(room["motion_true"])
        if kind == "lux":
            return room["lux"]
        if kind == "door":
            return int(room["door_open"])
        if kind == "window":
            return int(room["window_open"])
        if kind == "light_level":
            return room["lamp"]["brightness"] if room["lamp"]["on"] else 0
        if kind == "blinds":
            return room["blinds_pos"]
        if kind == "setpoint":
            return room["setpoint_c"]
        if kind == "audio_volume":
            return room["audio"]["volume"] if room["audio"]["on"] else 0
        raise ValueError(kind)

    def add_noise(self, kind, true, g, u):
        """g ~ N(0, 1), u ~ U(0, 1): wylosowane wcześniej, tu tylko użyte."""
        n = self.noise
        if kind == "temp":
            return true + g * n["temp_sd_c"]
        if kind == "lux":
            return max(0.0, true * (1 + g * n["lux_rel_sd"]))
        if kind == "motion":
            # PIR: osobę w ruchu wykrywa z pir_detect_prob, w pustym pokoju czasem fałszywy alarm
            if true:
                return 1 if u < n["pir_detect_prob"] else 0
            return 1 if u < n["pir_false_prob"] else 0
        if kind in CONTACTS:
            return 1 - true if u < n["contact_flip_prob"] else true
        return true  # potwierdzenia stanu urządzeń, pogoda, cena, energia: bez szumu

    def is_scheduled(self, sid, kind, true, tick):
        """Czy odczyt z tego kroku idzie do publikacji."""
        if kind in WEATHER:
            return tick % self.weather_every == 0
        if kind in CONTACTS:
            changed = self.last_true.get(sid) != true
            self.last_true[sid] = true
            return changed or tick % self.heartbeat_every == 0
        return True

    def delay(self, sid):
        """Opóźnienie czujnika teraz: ze scenariusza albo globalne, które operator może zmienić na żywo.
        Odczyty, które już czekają w kolejce, zachowują swój termin. Po skróceniu opóźnienia wychodzą więc
        razem z nowszymi, ale żaden nie ginie."""
        return self.sensor_delay.get(sid, self.noise["delay_ticks"])

    def step(self, tick, sim_time):
        """Mierzy wszystkie czujniki i zwraca rekordy, których czas publikacji to ten krok.
        Rekord: sensor, unit, tick i sim_time pomiaru, true, measured (None gdy nie publikujemy),
        dropped, fault, publish (czy wysłać na MQTT)."""
        for sid, kind, room_id in self.sensors:
            u_drop, g, u = self.rng.random(), self.rng.gauss(0, 1), self.rng.random()
            true = self.true_value(kind, room_id)
            measured = self.add_noise(kind, true, g, u)

            fault = self.faults.sensor_fault(sid)
            if fault == "sensor_freeze":
                # zamrożony czujnik powtarza ostatni odczyt, który agent dostał przed awarią
                if sid not in self.frozen:
                    self.frozen[sid] = self.last_measured.get(sid, measured)
                measured = self.frozen[sid]
            else:
                self.frozen.pop(sid, None)

            if not self.is_scheduled(sid, kind, true, tick):
                continue
            dropped = u_drop < self.noise["dropout_prob"]
            publish = not dropped and fault != "sensor_offline"
            if publish and fault is None:
                # tylko opublikowane: zgubiona próbka albo pomiar z wyłączonego czujnika nie może zostać zamrożony
                self.last_measured[sid] = measured
            record = {
                "sensor": sid, "unit": UNITS[kind], "tick": tick, "sim_time": sim_time,
                "true": round_value(true), "measured": round_value(measured) if publish else None,
                "dropped": dropped, "fault": fault, "publish": publish,
            }
            self.queue.append((tick + self.delay(sid), record))

        due = [rec for when, rec in self.queue if when == tick]
        self.queue = [(when, rec) for when, rec in self.queue if when != tick]
        return due


def round_value(x):
    return round(x, 3) if isinstance(x, float) else x
