"""Awarie czujników i aktuatorów (sekcja 7.4 specyfikacji).

Trzy źródła awarii:
  * scenariusz (zdarzenie 'fault') - zawsze w tym samym miejscu i czasie,
  * losowe (random_faults w sim.json albo w scenariuszu) - domyślnie wyłączone (prob_per_tick = 0).
  * na żywo (or/sim/control, cmd "fault") - włączana przez operatora w trakcie przebiegu.
Każdy początek i koniec awarii trafia do logu z polem source: "scenario", "random" albo "live".
"""
import json

SENSOR_FAULTS = ("sensor_freeze", "sensor_offline")
ACTUATOR_FAULTS = ("actuator_stuck",)


def name(x):
    """Nazwa z wiadomości do powodu odrzucenia. Brak nazwy albo nie-tekst zapisujemy jak w JSON (null, 5)."""
    return x if isinstance(x, str) else json.dumps(x, ensure_ascii=False)


class Faults:
    def __init__(self, world, random_cfg, rng, sensor_ids, actuator_ids):
        self.world = world
        self.random_cfg = random_cfg
        self.rng = rng
        self.targets = {"sensor": sorted(sensor_ids), "actuator": sorted(actuator_ids)}
        self.active = {}  # target -> {"fault", "target", "until_tick", "source"}

    def start(self, fault, target, duration_ticks, tick, source="scenario"):
        """Zwraca zdarzenie do logu."""
        if fault not in SENSOR_FAULTS + ACTUATOR_FAULTS:
            raise ValueError(f"nieznana awaria: {fault}")
        self.active[target] = {"fault": fault, "target": target,
                               "until_tick": tick + duration_ticks, "source": source}
        self.world.faults_active = list(self.active.values())
        return {"fault": fault, "target": target, "phase": "start", "source": source}

    def end(self, target):
        """Kończy trwającą awarię urządzenia przed czasem. Zwraca zdarzenie end do logu albo None."""
        f = self.active.pop(target, None)
        if f is None:
            return None
        self.world.faults_active = list(self.active.values())
        return {"fault": f["fault"], "target": target, "phase": "end", "source": f["source"]}

    def check_live(self, fault, target, duration_ticks):
        """Sprawdza awarię zleconą na żywo. Zwraca 'ok' albo powód odrzucenia."""
        if fault not in SENSOR_FAULTS + ACTUATOR_FAULTS:
            return f"unknown_fault:{name(fault)}"
        if target not in self.targets["sensor" if fault in SENSOR_FAULTS else "actuator"]:
            return f"unknown_target:{name(target)}"
        if isinstance(duration_ticks, bool) or not isinstance(duration_ticks, int) or duration_ticks < 1:
            return "invalid_value:duration_ticks"
        if target in self.active:  # jedno urządzenie nie ma dwóch awarii naraz
            return f"target_busy:{target}"
        return "ok"

    def step(self, tick):
        """Kończy awarie, którym minął czas, i ewentualnie zaczyna losową. Zwraca zdarzenia do logu."""
        events = []
        for target, f in list(self.active.items()):
            if tick >= f["until_tick"]:
                del self.active[target]
                events.append({"fault": f["fault"], "target": target, "phase": "end", "source": f["source"]})
        self.world.faults_active = list(self.active.values())

        # Losowa awaria: zawsze cztery losowania na krok, nawet gdy prob_per_tick = 0
        # albo wylosowane urządzenie już ma awarię. Liczba losowań nie zależy od stanu, więc przebieg zależy tylko od seeda.
        cfg = self.random_cfg
        u_occur, u_type, u_target, u_duration = (self.rng.random() for _ in range(4))
        if u_occur < cfg["prob_per_tick"] and cfg["types"]:
            fault = cfg["types"][int(u_type * len(cfg["types"]))]
            pool = self.targets["sensor" if fault in SENSOR_FAULTS else "actuator"]
            target = pool[int(u_target * len(pool))]
            if target not in self.active:  # jedno urządzenie nie ma dwóch awarii naraz
                low, high = cfg["duration_ticks"]
                duration = low + int(u_duration * (high - low + 1))
                events.append(self.start(fault, target, duration, tick, source="random"))
        return events

    def sensor_fault(self, sensor_id):
        """Nazwa aktywnej awarii czujnika albo None."""
        f = self.active.get(sensor_id)
        return f["fault"] if f and f["fault"] in SENSOR_FAULTS else None

    def actuator_stuck(self, actuator_id):
        f = self.active.get(actuator_id)
        return bool(f and f["fault"] == "actuator_stuck")
