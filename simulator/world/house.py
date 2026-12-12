"""Stan świata (prawdziwy stan, sekcja 4 specyfikacji) i jego stan początkowy.

Agenci nigdy nie widzą tego obiektu. Trafia tylko do logu (zdarzenie state)
i do wizualizatora (or/viewer/state).
"""


def round_floats(x, digits=3):
    """Zaokrągla wszystkie liczby zmiennoprzecinkowe w zagnieżdżonych słownikach i listach."""
    if isinstance(x, float):
        return round(x, digits)
    if isinstance(x, dict):
        return {k: round_floats(v, digits) for k, v in x.items()}
    if isinstance(x, list):
        return [round_floats(v, digits) for v in x]
    return x


class World:
    def __init__(self, cfg, clock):
        house, scen = cfg["house"], cfg["scenario"]
        self.house = house
        self.clock = clock

        # Stan początkowy: domyślny z house.json, nadpisany przez scenariusz.
        init = dict(house["initial_state"])
        init.update({k: v for k, v in scen["initial_state"].items() if k != "rooms"})
        per_room = scen["initial_state"].get("rooms", {})

        # Pogodę i cenę liczą weather.py i energy.py w każdym kroku, przed zapisem stanu.
        self.weather = {"t_out_c": None, "cloud": None, "rain": None,
                        "irradiance_w_m2": None, "outdoor_lux": None}
        self.price_pln_kwh = None
        self.tariff_zone = None

        self.rooms = {}
        for room_id, spec in house["rooms"].items():
            room = {
                "temp_c": init["temp_c"],
                "lux": 0.0,
                "lamp": {"on": False, "brightness": 100, "color": "#FFFFFF"},
                "blinds_pos": init["blinds_pos"] if spec["blinds"] else None,
                "blinds_target": init["blinds_pos"] if spec["blinds"] else None,
                "setpoint_c": init["setpoint_c"] if spec["thermostat"] else None,
                "heater_u": 0.0,
                "window_open": False if spec["window_m2"] > 0 else None,
                "door_open": room_id not in init["doors_closed"],
                "audio": {"on": False, "volume": 0, "scene": "off"} if spec["speaker"] else None,
                "occupants": [],
                "motion_true": False,
            }
            room.update(per_room.get(room_id, {}))
            self.rooms[room_id] = room

        # Pozycje i aktywności mieszkańców ustawia residents.py.
        self.residents = {
            r["id"]: {"location": "outside", "activity": None, "active": False, "pref_now_c": None}
            for r in house["residents"]
        }

        self.energy_kwh = {"base": 0.0}
        for room_id, spec in house["rooms"].items():
            if spec["heater_kw"] > 0:
                self.energy_kwh[f"heater_{room_id}"] = 0.0
            self.energy_kwh[f"light_{room_id}"] = 0.0
            if spec["speaker"]:
                self.energy_kwh[f"audio_{room_id}"] = 0.0
        self.energy_total_kwh = 0.0
        self.cost_total_pln = 0.0
        self.faults_active = []

    def has_device(self, room_id, device):
        """device: 'blinds', 'speaker', 'thermostat' albo 'window'."""
        spec = self.house["rooms"][room_id]
        if device == "window":
            return spec["window_m2"] > 0
        return bool(spec[device])

    def actuator_ids(self):
        """Aktuatory z contracts/api.md, tylko dla urządzeń, które są w pokoju."""
        ids = []
        for room_id in self.rooms:
            ids.append(f"light_{room_id}")
            if self.has_device(room_id, "blinds"):
                ids.append(f"blinds_{room_id}")
            if self.has_device(room_id, "thermostat"):
                ids.append(f"thermostat_{room_id}")
            if self.has_device(room_id, "speaker"):
                ids.append(f"audio_{room_id}")
        return sorted(ids)

    def to_dict(self):
        return round_floats({
            "tick": self.clock.tick,
            "sim_time": self.clock.iso(),
            "day_type": self.clock.day_type(),
            "weather": self.weather,
            "price_pln_kwh": self.price_pln_kwh,
            "tariff_zone": self.tariff_zone,
            "rooms": self.rooms,
            "residents": self.residents,
            "energy_kwh": self.energy_kwh,
            "energy_total_kwh": self.energy_total_kwh,
            "cost_total_pln": self.cost_total_pln,
            "faults_active": self.faults_active,
        })
