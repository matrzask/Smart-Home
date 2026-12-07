"""Testy fizyki (sekcja 5 specyfikacji). Każdy test ustawia warunki ręcznie, bez losowości."""
import copy
import math
import random

import pytest

from helpers import ROOT, make_world
from world import energy, light, thermal
from world.weather import Weather, value_at

DT = 60  # 1 krok = 1 minuta


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def isolated_world(t_out=0.0, temp=20.0):
    """Wszystkie drzwi zamknięte, nikogo w domu, noc (brak słońca), stała temperatura na zewnątrz."""
    world, cfg = make_world()
    world.weather.update({"t_out_c": t_out, "irradiance_w_m2": 0.0, "outdoor_lux": 0.0})
    for room in world.rooms.values():
        room["door_open"] = False
        room["temp_c"] = temp
    return world, cfg["sim"]["physics"]


# --- pogoda ---

def weather_params(**changes):
    _, cfg = make_world()
    p = copy.deepcopy(cfg["scenario"]["weather"])
    p.update(changes)
    return p, cfg["sim"]["physics"]


def run_weather(p, physics, start):
    world, _ = make_world(start_time=start)
    w = Weather(p, random.Random(0))
    w.step(world, world.clock, physics)
    return world.weather


def test_temperature_peaks_at_15():
    p, physics = weather_params(t_mean_c=0.0, t_amp_c=3.0, ar_sd_c=0.0)
    assert run_weather(p, physics, "2027-01-11T15:00:00")["t_out_c"] == pytest.approx(3.0)
    assert run_weather(p, physics, "2027-01-11T03:00:00")["t_out_c"] == pytest.approx(-3.0)


def test_no_sun_at_night():
    p, physics = weather_params()
    for t in ("2027-01-11T06:00:00", "2027-01-11T17:00:00", "2027-01-11T23:30:00"):
        w = run_weather(p, physics, t)
        assert w["irradiance_w_m2"] == 0 and w["outdoor_lux"] == 0


def test_sun_highest_at_noon_and_reduced_by_clouds():
    p, physics = weather_params(sunrise="06:00", sunset="18:00", cloud=[{"from": "00:00", "value": 0.0}])
    clear = run_weather(p, physics, "2027-01-11T12:00:00")
    assert clear["irradiance_w_m2"] == pytest.approx(p["irradiance_max_w_m2"])
    assert clear["outdoor_lux"] == pytest.approx(clear["irradiance_w_m2"] * physics["daylight_lux_per_w_m2"])
    p["cloud"] = [{"from": "00:00", "value": 1.0}]
    cloudy = run_weather(p, physics, "2027-01-11T12:00:00")
    assert cloudy["irradiance_w_m2"] == pytest.approx(0.25 * clear["irradiance_w_m2"])


def test_step_values():
    steps = [{"from": "06:00", "value": 0.2}, {"from": "12:00", "value": 0.9}]
    assert value_at(steps, 5 * 60) == 0.9    # przed pierwszym wpisem: ostatni z poprzedniej doby
    assert value_at(steps, 6 * 60) == 0.2
    assert value_at(steps, 13 * 60) == 0.9


def test_weather_same_seed_same_values():
    p, physics = weather_params()
    def series(seed):
        world, _ = make_world()
        w = Weather(p, random.Random(seed))
        out = []
        for _ in range(50):
            w.step(world, world.clock, physics)
            out.append(world.weather["t_out_c"])
            world.clock.advance()
        return out
    assert series(1) == series(1)
    assert series(1) != series(2)


# --- rolety i światło ---

def test_blinds_reach_target_within_2_ticks():
    world, physics = isolated_world()
    salon = world.rooms["salon"]
    salon["blinds_target"] = 0
    light.step_blinds(world, physics)
    assert salon["blinds_pos"] == 50       # maks. 50% na krok
    light.step_blinds(world, physics)
    assert salon["blinds_pos"] == 0
    salon["blinds_target"] = 35
    light.step_blinds(world, physics)
    assert salon["blinds_pos"] == 35       # nie przejeżdża celu
    light.step_blinds(world, physics)
    assert salon["blinds_pos"] == 35


def test_closed_blinds_block_daylight():
    world, physics = isolated_world()
    world.weather["outdoor_lux"] = 20000.0
    world.rooms["salon"]["blinds_pos"] = 0
    light.update_lux(world, physics)
    assert world.rooms["salon"]["lux"] == 0
    assert world.rooms["kuchnia"]["lux"] > 0          # rolety odsłonięte
    assert world.rooms["lazienka"]["lux"] == 0        # brak okna


def test_daylight_formula():
    world, physics = isolated_world()
    world.weather["outdoor_lux"] = 10000.0
    light.update_lux(world, physics)
    # salon: okno 3 m², podłoga 25 m², przepuszczalność 0.1, rolety 100
    assert world.rooms["salon"]["lux"] == pytest.approx(10000 * 3 / 25 * 0.1)


def test_lamp_adds_light_and_lux_is_clipped():
    world, physics = isolated_world()
    world.rooms["salon"]["lamp"].update({"on": True, "brightness": 50})
    light.update_lux(world, physics)
    assert world.rooms["salon"]["lux"] == pytest.approx(150)       # 50% z 300 lx
    world.weather["outdoor_lux"] = 1e6
    light.update_lux(world, physics)
    assert world.rooms["salon"]["lux"] == 2000


# --- ogrzewanie i temperatura ---

def test_heater_follows_setpoint_with_inertia():
    world, physics = isolated_world(temp=18.0)
    salon = world.rooms["salon"]
    salon["setpoint_c"] = 22.0          # 4 °C poniżej nastawy -> u_target = 1
    thermal.step_heaters(world, physics)
    assert salon["heater_u"] == pytest.approx(0.2)     # bezwładność 0.2 na krok
    thermal.step_heaters(world, physics)
    assert salon["heater_u"] == pytest.approx(0.36)
    salon["temp_c"] = 23.0              # powyżej nastawy -> u_target = 0
    thermal.step_heaters(world, physics)
    assert salon["heater_u"] < 0.36
    assert world.rooms["korytarz"]["heater_u"] == 0    # brak grzejnika


def test_salon_cooling_rate_matches_spec():
    """Spec 5.5: salon, t_out = 0, bez grzania i ludzi, T = 20 -> spadek ok. 0.06 °C/min."""
    world, physics = isolated_world(t_out=0.0, temp=20.0)
    thermal.step_temperatures(world, physics, DT)
    assert 20.0 - world.rooms["salon"]["temp_c"] == pytest.approx(0.06, abs=0.001)


def test_without_heating_temperature_falls_to_outside():
    world, physics = isolated_world(t_out=0.0, temp=20.0)
    temps = []
    for _ in range(3000):
        thermal.step_temperatures(world, physics, DT)
        temps.append(world.rooms["salon"]["temp_c"])
    assert all(a > b for a, b in zip(temps, temps[1:]))    # monotonicznie w dół
    assert temps[-1] > 0.0 and temps[-1] < 1.0             # blisko t_out, nigdy poniżej


def test_full_heating_equilibrium_about_26_above_outside():
    """Spec 5.5: pełne grzanie -> równowaga ok. 26 °C powyżej t_out (2000 W / 75 W/K = 26.7)."""
    world, physics = isolated_world(t_out=0.0, temp=20.0)
    salon = world.rooms["salon"]
    temps = []
    for _ in range(5000):
        salon["heater_u"] = 1.0
        thermal.step_temperatures(world, physics, DT)
        temps.append(salon["temp_c"])
    assert all(a < b for a, b in zip(temps, temps[1:]))    # rośnie
    assert temps[-1] == pytest.approx(2000 / 75, abs=0.1)


def test_door_exchange_conserves_heat():
    """Ciepło, które wypływa przez drzwi z pokoju, wpływa do korytarza."""
    world, physics = isolated_world(t_out=20.0, temp=20.0)
    world.rooms["salon"]["temp_c"] = 25.0
    closed = thermal.heat_flows_w(world, physics)
    world.rooms["salon"]["door_open"] = True
    opened = thermal.heat_flows_w(world, physics)
    assert opened["salon"] - closed["salon"] == pytest.approx(-50 * 5)
    assert opened["korytarz"] - closed["korytarz"] == pytest.approx(50 * 5)
    assert opened["kuchnia"] == closed["kuchnia"]


def test_front_door_and_window_cool_down():
    world, physics = isolated_world(t_out=0.0, temp=20.0)
    q_closed = thermal.heat_flows_w(world, physics)
    world.rooms["korytarz"]["door_open"] = True
    world.rooms["salon"]["window_open"] = True
    q_open = thermal.heat_flows_w(world, physics)
    assert q_open["korytarz"] - q_closed["korytarz"] == pytest.approx(-50 * 20)
    assert q_open["salon"] - q_closed["salon"] == pytest.approx(-100 * 20)


def test_people_and_sun_warm_up():
    world, physics = isolated_world(t_out=20.0, temp=20.0)
    world.rooms["salon"]["occupants"] = ["rodzic_1", "rodzic_2"]
    world.weather["irradiance_w_m2"] = 100.0
    q = thermal.heat_flows_w(world, physics)
    assert q["salon"] == pytest.approx(2 * 100 + 0.6 * 100 * 3.0)
    world.rooms["salon"]["blinds_pos"] = 0
    assert thermal.heat_flows_w(world, physics)["salon"] == pytest.approx(200)


# --- energia ---

def test_tariff_zones():
    cheap = [[22, 6], [13, 15]]
    assert energy.is_cheap(23.5, cheap) and energy.is_cheap(2.0, cheap) and energy.is_cheap(13.0, cheap)
    assert not energy.is_cheap(6.0, cheap) and not energy.is_cheap(15.0, cheap) and not energy.is_cheap(20.0, cheap)


def test_energy_and_cost():
    world, physics = isolated_world()
    _, cfg = make_world()
    tariff = cfg["sim"]["tariff"]
    world.rooms["salon"]["lamp"].update({"on": True, "brightness": 100})   # 60 W
    world.rooms["salon"]["audio"]["on"] = True                             # 30 W
    world.rooms["salon"]["heater_u"] = 0.5                                 # 1000 W
    for _ in range(60):
        energy.step(world, physics, tariff, 20.0, DT)                      # godzina w strefie drogiej
    assert world.tariff_zone == "peak"
    assert world.energy_kwh["light_salon"] == pytest.approx(0.06)
    assert world.energy_kwh["audio_salon"] == pytest.approx(0.03)
    assert world.energy_kwh["heater_salon"] == pytest.approx(1.0)
    assert world.energy_kwh["base"] == pytest.approx(0.05)
    assert world.energy_total_kwh == pytest.approx(1.14)
    assert world.cost_total_pln == pytest.approx(1.14 * 1.10)
    assert math.isclose(sum(world.energy_kwh.values()), world.energy_total_kwh)
