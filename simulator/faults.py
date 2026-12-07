"""Awarie czujników i aktuatorów (sekcja 7.4 specyfikacji).

Awarie wstrzykuje scenariusz (zdarzenie 'fault'). Każdy początek i koniec trafia do logu.
"""

SENSOR_FAULTS = ("sensor_freeze", "sensor_offline")
ACTUATOR_FAULTS = ("actuator_stuck",)


class Faults:
    def __init__(self, world):
        self.world = world
        self.active = {}  # target -> {"fault", "target", "until_tick"}

    def start(self, fault, target, duration_ticks, tick):
        """Zwraca zdarzenie do logu."""
        if fault not in SENSOR_FAULTS + ACTUATOR_FAULTS:
            raise ValueError(f"nieznana awaria: {fault}")
        self.active[target] = {"fault": fault, "target": target, "until_tick": tick + duration_ticks}
        self.world.faults_active = list(self.active.values())
        return {"fault": fault, "target": target, "phase": "start"}

    def step(self, tick):
        """Kończy awarie, którym minął czas. Zwraca zdarzenia do logu."""
        ended = []
        for target, f in list(self.active.items()):
            if tick >= f["until_tick"]:
                del self.active[target]
                ended.append({"fault": f["fault"], "target": target, "phase": "end"})
        self.world.faults_active = list(self.active.values())
        return ended

    def sensor_fault(self, sensor_id):
        """Nazwa aktywnej awarii czujnika albo None."""
        f = self.active.get(sensor_id)
        return f["fault"] if f and f["fault"] in SENSOR_FAULTS else None

    def actuator_stuck(self, actuator_id):
        f = self.active.get(actuator_id)
        return bool(f and f["fault"] == "actuator_stuck")
