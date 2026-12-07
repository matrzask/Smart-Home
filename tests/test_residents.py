"""Testy mieszkańców (sekcja 6 specyfikacji)."""
import random

import pytest

from helpers import ROOT, make_world
from world.residents import DRAWS, OUTSIDE, Residents, pick_room


@pytest.fixture(autouse=True)
def in_project_root(monkeypatch):
    monkeypatch.chdir(ROOT)


def make_residents(start="2027-01-11T00:00:00", seed=1):
    world, cfg = make_world(start_time=start)
    return world, Residents(world, random.Random(seed))


def draws(**values):
    """Ręcznie ustawione losowania. Domyślnie 0.99: nic się nie dzieje (brak ruchu, brak działań)."""
    d = {name: 0.99 for name in DRAWS}
    d.update(values)
    return d


def run_day(seed, start="2027-01-11T00:00:00", ticks=24 * 60):
    """Przebieg samych mieszkańców. Zwraca listę (minuta doby, {id: lokalizacja})."""
    world, res = make_residents(start, seed)
    history = []
    for _ in range(ticks):
        res.step()
        history.append((world.clock.minute_of_day(), {r: s["location"] for r, s in world.residents.items()}))
        world.clock.advance()
    return history


def test_pick_room():
    rooms = {"salon": 0.6, "kuchnia": 0.3, "lazienka": 0.1}
    assert pick_room(rooms, 0.0) == "salon"
    assert pick_room(rooms, 0.65) == "kuchnia"
    assert pick_room(rooms, 0.95) == "lazienka"
    assert pick_room(rooms, 0.9999999999) == "lazienka"


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_child_at_school_on_weekday(seed):
    """Dziecko poza domem 07:45-14:30 (z zapasem na codzienne przesunięcie ok. 10 min)."""
    for minute, where in run_day(seed):
        if 8 * 60 + 30 <= minute < 13 * 60 + 45:
            assert where["dziecko"] == OUTSIDE
        if minute < 7 * 60 or minute >= 15 * 60 + 15:
            assert where["dziecko"] in ("pokoj_dziecka", "salon", "kuchnia", "lazienka")


def test_parents_at_home_on_weekend_afternoon():
    for minute, where in run_day(1, start="2027-01-16T00:00:00"):   # sobota
        if 12 * 60 + 45 <= minute < 16 * 60:
            assert where["rodzic_1"] != OUTSIDE and where["rodzic_2"] != OUTSIDE


def test_nobody_in_two_places():
    world, res = make_residents()
    for _ in range(24 * 60):
        res.step()
        for rid, state in world.residents.items():
            rooms_with_rid = [r for r, room in world.rooms.items() if rid in room["occupants"]]
            expected = [] if state["location"] == OUTSIDE else [state["location"]]
            assert rooms_with_rid == expected
        world.clock.advance()


def test_same_seed_same_day():
    assert run_day(7) == run_day(7)
    assert run_day(7) != run_day(8)


def test_agent_actions_do_not_change_residents():
    """Zmiany światła i temperatury (to, co robią agenci) nie zmieniają ruchu mieszkańców."""
    def trajectory(meddle):
        world, res = make_residents(seed=3)
        noise = random.Random(99)
        out = []
        for _ in range(24 * 60):
            if meddle:
                for room in world.rooms.values():
                    room["lamp"]["on"] = noise.random() < 0.5
                    room["lux"] = noise.uniform(0, 500)
                    room["temp_c"] = noise.uniform(15, 30)
            res.step()
            out.append({r: (s["location"], s["activity"], s["active"]) for r, s in world.residents.items()})
            world.clock.advance()
        return out
    assert trajectory(False) == trajectory(True)


def test_start_places_people_by_schedule():
    world, _ = make_residents(start="2027-01-11T12:00:00")     # poniedziałek, wszyscy poza domem
    assert all(s["location"] == OUTSIDE for s in world.residents.values())
    world, _ = make_residents(start="2027-01-11T03:00:00")     # noc
    assert world.residents["rodzic_1"]["location"] == "sypialnia"
    assert world.residents["dziecko"]["location"] == "pokoj_dziecka"
    assert world.rooms["sypialnia"]["occupants"] == ["rodzic_1", "rodzic_2"]


def test_day_shift_redrawn_each_day():
    world, res = make_residents(start="2027-01-11T23:59:00")
    before = dict(res.shift_min)
    world.clock.advance()
    res.step()
    assert res.shift_min != before


def test_pref_now_periods():
    for start, expected in (("2027-01-11T10:00:00", 21.0), ("2027-01-11T18:00:00", 22.0),
                            ("2027-01-11T23:00:00", 19.0), ("2027-01-11T05:59:00", 19.0)):
        _, res = make_residents(start=start)
        assert res.pref_now("rodzic_1") == expected


# --- drzwi i przejścia ---

class NoMoveRng:
    """Zawsze 0.99: nikt się nie rusza i nic nie robi, kto jest we właściwym pokoju, ten zostaje."""
    def random(self):
        return 0.99

    def gauss(self, mu, sd):
        return 0.0


def test_door_opens_for_one_tick_and_closes():
    world, res = make_residents(start="2027-01-11T18:00:00")
    world.rooms["salon"]["door_open"] = False
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "salon", draws())
    assert world.rooms["salon"]["door_open"] is True
    res.rng = NoMoveRng()
    res.step()
    assert world.rooms["salon"]["door_open"] is False


def test_door_sometimes_stays_open():
    world, res = make_residents(start="2027-01-11T18:00:00")
    world.rooms["sypialnia"]["door_open"] = False
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "sypialnia", draws(door_to=0.05))
    assert "sypialnia" not in res.doors_to_close


def test_leaving_home_uses_front_door_and_hall():
    world, res = make_residents(start="2027-01-11T18:00:00")
    src = world.residents["rodzic_1"]["location"]
    res.transit_hall = False
    res.move("rodzic_1", src, OUTSIDE, draws(door_from=0.05))
    assert world.residents["rodzic_1"]["location"] == OUTSIDE
    assert world.rooms["korytarz"]["door_open"] is True
    assert "korytarz" in res.doors_to_close          # drzwi wejściowe zawsze się zamykają
    assert res.transit_hall is True
    assert "rodzic_1" not in world.rooms[src]["occupants"]


def test_hall_motion_while_passing_through():
    world, res = make_residents(start="2027-01-11T18:00:00", seed=1)
    seen = False
    for _ in range(300):
        res.step()
        if res.transit_hall:
            assert world.rooms["korytarz"]["motion_true"] is True
            seen = True
        world.clock.advance()
    assert seen


def test_motion_only_with_active_occupant():
    world, res = make_residents(start="2027-01-11T03:00:00")
    for _ in range(200):
        res.step()
        for room_id, room in world.rooms.items():
            active = any(world.residents[r]["active"] for r in room["occupants"])
            assert room["motion_true"] == (active or (room_id == "korytarz" and res.transit_hall))
        world.clock.advance()


# --- ręczne działania ---

def test_light_on_when_entering_dark_room():
    world, res = make_residents(start="2027-01-11T18:00:00")
    world.rooms["kuchnia"]["lux"] = 10.0
    world.rooms["kuchnia"]["lamp"]["on"] = False
    actions = res.move("rodzic_1", world.residents["rodzic_1"]["location"], "kuchnia", draws(light_on=0.1))
    assert world.rooms["kuchnia"]["lamp"] == {"on": True, "brightness": 80, "color": "#FFFFFF"}
    assert actions[-1]["cause"] == "light_on"


def test_no_light_when_room_is_bright():
    world, res = make_residents(start="2027-01-11T18:00:00")
    world.rooms["kuchnia"]["lux"] = 300.0
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "kuchnia", draws(light_on=0.1))
    assert world.rooms["kuchnia"]["lamp"]["on"] is False


def test_last_person_leaving_may_turn_light_off():
    world, res = make_residents(start="2027-01-11T03:00:00")
    room = world.rooms["pokoj_dziecka"]
    room["lamp"]["on"] = True
    actions = res.move("dziecko", "pokoj_dziecka", "kuchnia", draws(light_off=0.1))
    assert room["lamp"]["on"] is False and actions[0]["cause"] == "light_off"
    # w sypialni zostaje drugi rodzic, więc pierwszy wychodzący nie gasi
    world.rooms["sypialnia"]["lamp"]["on"] = True
    res.move("rodzic_1", "sypialnia", "kuchnia", draws(light_off=0.1))
    assert world.rooms["sypialnia"]["lamp"]["on"] is True


def test_thermostat_override_after_30_uncomfortable_ticks():
    world, res = make_residents(start="2027-01-11T18:00:00")
    res.shift_min = {r: 0 for r in res.shift_min}
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "salon", draws())
    world.rooms["salon"]["temp_c"] = 18.0          # wieczorem rodzic_1 woli 22 °C
    for i in range(29):
        assert res.step_person("rodzic_1", draws(thermostat=0.0)) == []
    actions = res.step_person("rodzic_1", draws(thermostat=0.0))
    assert actions == [{"resident": "rodzic_1", "target": "thermostat_salon", "value": 22.0,
                        "cause": "thermostat_override"}]
    assert world.rooms["salon"]["setpoint_c"] == 22.0


def test_window_opened_when_too_warm_and_closed_later():
    world, res = make_residents(start="2027-01-11T18:00:00")
    res.shift_min = {r: 0 for r in res.shift_min}
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "salon", draws())
    world.rooms["salon"]["temp_c"] = 25.0          # więcej niż 22 + 2
    actions = res.step_person("rodzic_1", draws(window=0.0, window_ticks=0.0))
    assert actions[-1] == {"resident": "rodzic_1", "target": "window_salon", "value": True, "cause": "window"}
    assert world.rooms["salon"]["window_open"] is True
    closed_at = None
    for i in range(1, 15):
        world.clock.advance()
        if any(a["target"] == "window_salon" and a["value"] is False for a in res.step()):
            closed_at = i
    assert closed_at == 10                         # 10-20 kroków, window_ticks = 0 -> 10
    assert world.rooms["salon"]["window_open"] is False


def test_override_brings_child_home_early():
    world, res = make_residents(start="2027-01-11T13:00:00")
    assert world.residents["dziecko"]["location"] == OUTSIDE
    res.set_override("dziecko", "home", "pokoj_dziecka", 180)
    res.step()
    assert world.residents["dziecko"]["location"] == "pokoj_dziecka"
    assert world.residents["dziecko"]["activity"] == "home"


def test_lights_on_at_start_for_awake_people_in_dark():
    """Lux = 0 na starcie (helper nie liczy światła), więc pokoje z kimś, kto nie śpi, mają zapalone lampy."""
    world, _ = make_residents(start="2027-01-11T18:00:00")
    for room in world.rooms.values():
        awake = [r for r in room["occupants"] if world.residents[r]["activity"] != "sleep"]
        assert room["lamp"]["on"] == bool(awake)


def test_no_lights_at_start_for_sleeping_people():
    world, _ = make_residents(start="2027-01-11T03:00:00")
    assert not any(room["lamp"]["on"] for room in world.rooms.values())


def test_no_lights_at_start_in_bright_room():
    world, cfg = make_world(start_time="2027-01-11T18:00:00")
    for room in world.rooms.values():
        room["lux"] = 500.0
    Residents(world, random.Random(1))
    assert not any(room["lamp"]["on"] for room in world.rooms.values())


def test_discomfort_counts_in_room_without_thermostat():
    """W korytarzu (bez termostatu) dyskomfort rośnie, ale nastawy nie da się tam zmienić.
    Po przejściu do pokoju z termostatem osoba może zareagować od razu."""
    world, res = make_residents(start="2027-01-11T18:00:00")
    res.shift_min = {r: 0 for r in res.shift_min}
    world.house["residents"][0]["schedule"]["weekday"][3]["rooms"] = {"korytarz": 0.5, "salon": 0.5}
    res.move("rodzic_1", world.residents["rodzic_1"]["location"], "korytarz", draws())
    for room in world.rooms.values():
        room["temp_c"] = 18.0
    for _ in range(40):
        assert res.step_person("rodzic_1", draws(thermostat=0.0)) == []
    assert res.uncomfortable["rodzic_1"] == 40
    assert world.rooms["korytarz"]["setpoint_c"] is None
    res.move("rodzic_1", "korytarz", "salon", draws())
    actions = res.step_person("rodzic_1", draws(thermostat=0.0))
    assert actions[-1]["target"] == "thermostat_salon"
