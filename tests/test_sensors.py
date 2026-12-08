"""Testy czujników i awarii (sekcja 7 specyfikacji)."""
import copy
import random
import re
import statistics

import pytest

from faults import Faults
from helpers import ROOT, make_world, run_offline
from sensors import Sensors, sensor_list


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def make_sensors(noise=None, scenario_extra=None, seed=1, **sim_changes):
    world, cfg = make_world()
    sim = copy.deepcopy(cfg["sim"])
    sim["noise"].update(noise or {})
    sim.update(sim_changes)
    scen = dict(cfg["scenario"], **(scenario_extra or {}))
    world.weather.update({"t_out_c": 1.0, "cloud": 0.5, "rain": 0, "irradiance_w_m2": 0.0, "outdoor_lux": 0.0})
    world.price_pln_kwh = 1.1
    faults = Faults(world, sim["random_faults"], random.Random(0), [], [])
    return world, Sensors(world, sim, scen, random.Random(seed), faults), faults


def run_ticks(world, sensors, n, start=0):
    """Zwraca wszystkie rekordy z n kroków."""
    out = []
    for tick in range(start, start + n):
        out += sensors.step(tick, f"t{tick}")
    return out


def test_sensor_list_matches_contract_and_devices():
    world, _ = make_world()
    ids = [sid for sid, _, _ in sensor_list(world)]
    assert ids == sorted(ids)
    assert len(ids) == 51
    for sid in ids:   # każda nazwa pasuje do wzorca z contracts/api.md
        assert re.fullmatch(r"(temp|motion|lux|door|window|light_level|blinds|setpoint|audio_volume)_[a-z_]+"
                            r"|weather_(temp_out|cloud|rain)|price_now|energy_total", sid)
    for missing in ("setpoint_korytarz", "blinds_lazienka", "window_korytarz", "audio_volume_sypialnia"):
        assert missing not in ids
    for present in ("door_korytarz", "window_salon", "setpoint_lazienka", "audio_volume_kuchnia"):
        assert present in ids


def test_dropout_one_publishes_nothing():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 1.0})
    records = run_ticks(world, sensors, 30)
    assert records and not any(r["publish"] for r in records)
    assert all(r["dropped"] and r["measured"] is None for r in records)


def test_no_noise_gives_true_values():
    world, sensors, _ = make_sensors(noise={"temp_sd_c": 0, "lux_rel_sd": 0, "dropout_prob": 0,
                                            "pir_detect_prob": 1, "pir_false_prob": 0, "contact_flip_prob": 0})
    for r in run_ticks(world, sensors, 20):
        assert r["measured"] == r["true"] and r["publish"]


def test_temperature_noise_level():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0})
    errors = [r["measured"] - r["true"] for r in run_ticks(world, sensors, 2000) if r["sensor"] == "temp_salon"]
    assert abs(statistics.mean(errors)) < 0.03
    assert statistics.pstdev(errors) == pytest.approx(0.3, abs=0.03)


def test_pir_misses_and_false_alarms():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0, "pir_detect_prob": 0.9, "pir_false_prob": 0.05})
    world.rooms["salon"]["motion_true"] = True
    world.rooms["kuchnia"]["motion_true"] = False
    records = run_ticks(world, sensors, 4000)
    salon = [r["measured"] for r in records if r["sensor"] == "motion_salon"]
    kitchen = [r["measured"] for r in records if r["sensor"] == "motion_kuchnia"]
    assert statistics.mean(salon) == pytest.approx(0.9, abs=0.02)
    assert statistics.mean(kitchen) == pytest.approx(0.05, abs=0.015)


def test_lux_relative_noise_never_negative():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0, "lux_rel_sd": 2.0})
    world.rooms["salon"]["lux"] = 100.0
    values = [r["measured"] for r in run_ticks(world, sensors, 500) if r["sensor"] == "lux_salon"]
    assert min(values) == 0.0 and max(values) > 100


def test_contacts_on_change_and_heartbeat():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0})
    ticks = []
    for tick in range(25):
        world.rooms["salon"]["door_open"] = 3 <= tick < 7       # otwarte w krokach 3-6
        ticks += [r["tick"] for r in sensors.step(tick, "") if r["sensor"] == "door_salon"]
    assert ticks == [0, 3, 7, 10, 20]


def test_weather_published_every_15_ticks():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0})
    ticks = [r["tick"] for r in run_ticks(world, sensors, 40) if r["sensor"] == "weather_temp_out"]
    assert ticks == [0, 15, 30]


def test_delay_publishes_k_ticks_later_with_measurement_tick():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0, "delay_ticks": 3})
    out = {}
    for tick in range(10):
        world.rooms["salon"]["temp_c"] = 20.0 + tick         # wartość mówi, z którego kroku jest odczyt
        out[tick] = [r for r in sensors.step(tick, f"t{tick}") if r["sensor"] == "temp_salon"]
    assert out[0] == out[1] == out[2] == []
    for tick in range(3, 10):
        (r,) = out[tick]
        assert r["tick"] == tick - 3 and r["sim_time"] == f"t{tick - 3}"
        assert r["true"] == 20.0 + tick - 3


def test_per_sensor_delay_from_scenario():
    world, sensors, _ = make_sensors(noise={"dropout_prob": 0}, scenario_extra={"sensor_delay": {"temp_salon": 2}})
    records = run_ticks(world, sensors, 5)
    assert [r["tick"] for r in records if r["sensor"] == "temp_salon"] == [0, 1, 2]
    assert [r["tick"] for r in records if r["sensor"] == "temp_kuchnia"] == [0, 1, 2, 3, 4]


def test_sensor_draws_do_not_depend_on_state():
    """Losowania czujników nie zależą od stanu świata (np. drzwi), więc szum temperatury jest ten sam."""
    def temp_errors(open_doors):
        world, sensors, _ = make_sensors()
        errs = []
        for tick in range(100):
            for room in world.rooms.values():
                room["door_open"] = open_doors and tick % 2 == 0
            errs += [r["measured"] for r in sensors.step(tick, "") if r["sensor"] == "temp_salon"]
        return errs
    assert temp_errors(False) == temp_errors(True)


# --- awarie ---

def test_sensor_freeze_repeats_last_value():
    world, sensors, faults = make_sensors(noise={"dropout_prob": 0})
    values = []
    for tick in range(20):
        world.rooms["salon"]["temp_c"] = 20.0 + tick
        if tick == 5:
            faults.start("sensor_freeze", "temp_salon", 10, tick)
        faults.step(tick)
        (r,) = [r for r in sensors.step(tick, "") if r["sensor"] == "temp_salon"]
        values.append((r["measured"], r["fault"]))
    frozen = values[4][0]
    assert all(v == (frozen, "sensor_freeze") for v in values[5:15])
    assert values[15][1] is None and values[15][0] != frozen


def test_sensor_offline_publishes_nothing_but_is_logged():
    world, sensors, faults = make_sensors(noise={"dropout_prob": 0})
    faults.start("sensor_offline", "motion_salon", 5, 0)
    records = []
    for tick in range(8):
        faults.step(tick)
        records += [r for r in sensors.step(tick, "") if r["sensor"] == "motion_salon"]
    assert [r["publish"] for r in records] == [False] * 5 + [True] * 3
    assert all(r["fault"] == "sensor_offline" and r["measured"] is None for r in records[:5])


def make_faults(prob=0.0, seed=0):
    world, cfg = make_world()
    random_cfg = dict(cfg["sim"]["random_faults"], prob_per_tick=prob)
    sensor_ids = [sid for sid, _, _ in sensor_list(world)]
    return world, Faults(world, random_cfg, random.Random(seed), sensor_ids, world.actuator_ids())


def test_fault_start_and_end_events():
    world, faults = make_faults()
    assert faults.start("actuator_stuck", "light_salon", 3, 10) == \
        {"fault": "actuator_stuck", "target": "light_salon", "phase": "start", "source": "scenario"}
    assert faults.actuator_stuck("light_salon") and world.faults_active
    assert faults.step(12) == []
    assert faults.step(13) == [{"fault": "actuator_stuck", "target": "light_salon", "phase": "end",
                                "source": "scenario"}]
    assert not faults.actuator_stuck("light_salon") and world.faults_active == []
    with pytest.raises(ValueError):
        faults.start("pozar", "temp_salon", 1, 0)


def test_random_faults_off_by_default():
    _, faults = make_faults(prob=0.0)
    assert all(faults.step(t) == [] for t in range(5000))


def test_random_faults_when_enabled():
    world, faults = make_faults(prob=0.05)
    starts = []
    for t in range(2000):
        for e in faults.step(t):
            assert e["source"] == "random"
            if e["phase"] == "start":
                starts.append(e)
                f = faults.active[e["target"]]
                assert 30 <= f["until_tick"] - t <= 120
                if f["fault"] == "actuator_stuck":
                    assert e["target"] in world.actuator_ids()
                else:
                    assert e["target"] in [sid for sid, _, _ in sensor_list(world)]
    assert len(starts) == pytest.approx(100, abs=30)
    assert {e["fault"] for e in starts} == {"sensor_freeze", "sensor_offline", "actuator_stuck"}


def test_random_faults_repeatable():
    def history(seed):
        _, faults = make_faults(prob=0.05, seed=seed)
        return [e for t in range(500) for e in faults.step(t)]
    assert history(3) == history(3)
    assert history(3) != history(4)


# --- pełny przebieg ---

def test_noise_level_does_not_change_residents(tmp_path):
    """Spec 14.2: ten sam seed, inny temp_sd_c -> identyczne pozycje mieszkańców."""
    import json
    sim = json.loads((ROOT / "config/sim.json").read_text(encoding="utf-8"))
    sim["noise"]["temp_sd_c"] = 2.0
    sim["noise"]["dropout_prob"] = 0.3
    noisy = tmp_path / "noisy.json"
    noisy.write_text(json.dumps(sim))
    def positions(events):
        return [{r: s["location"] for r, s in e["state"]["residents"].items()} for e in events if e["type"] == "state"]
    a = run_offline(tmp_path, "a", "--seed", "4")
    b = run_offline(tmp_path, "b", "--seed", "4", "--config", str(noisy))
    assert positions(a) == positions(b)
    assert [e for e in a if e["type"] == "sensor"] != [e for e in b if e["type"] == "sensor"]


def test_sensor_log_fields(tmp_path):
    events = run_offline(tmp_path, "a")
    sensors = [e for e in events if e["type"] == "sensor"]
    assert sensors
    for e in sensors[:200]:
        assert set(e) == {"type", "tick", "sim_time", "sensor", "true", "measured", "dropped",
                          "delayed_from_tick", "fault"}
        assert e["delayed_from_tick"] == e["tick"]          # domyślnie bez opóźnienia


def test_end_fault_early():
    world, faults = make_faults()
    faults.start("sensor_offline", "temp_salon", 50, 0, source="live")
    assert faults.end("temp_salon") == {"fault": "sensor_offline", "target": "temp_salon", "phase": "end",
                                        "source": "live"}
    assert world.faults_active == [] and faults.end("temp_salon") is None


def test_freeze_after_offline_uses_last_published_value():
    world, sensors, faults = make_sensors(noise={"dropout_prob": 0})
    published = {}
    for tick in range(12):
        world.rooms["salon"]["temp_c"] = 20.0 + tick
        if tick == 3:
            faults.start("sensor_offline", "temp_salon", 4, tick)   # kroki 3-6 bez publikacji
        if tick == 7:
            faults.start("sensor_freeze", "temp_salon", 5, tick)
        faults.step(tick)
        (r,) = [r for r in sensors.step(tick, "") if r["sensor"] == "temp_salon"]
        published[tick] = r["measured"]
    assert all(published[t] is None for t in range(3, 7))
    assert all(published[t] == published[2] for t in range(7, 12))  # wartość z kroku 2, nie z czasu wyłączenia


def test_freeze_after_dropped_sample_uses_last_published_value():
    world, sensors, faults = make_sensors(noise={"dropout_prob": 0})
    for tick in range(3):
        world.rooms["salon"]["temp_c"] = 20.0 + tick
        faults.step(tick)
        if tick == 2:
            sensors.noise["dropout_prob"] = 1.0  # próbka z kroku 2 ginie
        records = [r for r in sensors.step(tick, "") if r["sensor"] == "temp_salon"]
        if tick == 1:
            last_seen = records[0]["measured"]
    sensors.noise["dropout_prob"] = 0
    faults.start("sensor_freeze", "temp_salon", 5, 3)
    faults.step(3)
    (r,) = [r for r in sensors.step(3, "") if r["sensor"] == "temp_salon"]
    assert r["measured"] == last_seen
