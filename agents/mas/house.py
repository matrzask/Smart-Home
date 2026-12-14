"""Stała wiedza o domu z contracts/api.md: pokoje i urządzenia. Agent nie czyta jej z symulatora."""

ROOMS = ("salon", "kuchnia", "sypialnia", "pokoj_dziecka", "lazienka", "korytarz")
HALL = "korytarz"

# rodzaj aktuatora -> pokoje, w których jest to urządzenie
DEVICES = {
    "light": ROOMS,
    "blinds": ("salon", "kuchnia", "sypialnia", "pokoj_dziecka"),
    "thermostat": ("salon", "kuchnia", "sypialnia", "pokoj_dziecka", "lazienka"),
    "audio": ("salon", "kuchnia", "pokoj_dziecka"),
}

# rodzaj aktuatora -> czujnik, który potwierdza jego stan
CONFIRM_SENSOR = {"light": "light_level", "blinds": "blinds", "thermostat": "setpoint", "audio": "audio_volume"}

# rodzaj aktuatora -> agent, który nim steruje
DEVICE_AGENT = {"light": "light_agent", "blinds": "blinds_agent",
                "thermostat": "heating_agent", "audio": "audio_agent"}


def split_actuator(actuator_id):
    """'light_pokoj_dziecka' -> ('light', 'pokoj_dziecka')."""
    kind, _, room = str(actuator_id).partition("_")
    return kind, room


def split_sensor(sensor_id):
    """'light_level_salon' -> ('light_level', 'salon'); 'price_now' -> ('price_now', None)."""
    for room in ROOMS:
        if sensor_id.endswith("_" + room):
            return sensor_id[:-len(room) - 1], room
    return sensor_id, None
