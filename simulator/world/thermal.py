"""Ogrzewanie (sekcja 5.4) i temperatura w pomieszczeniach, model RC (sekcja 5.5)."""
from world.light import blinds_fraction


def heater_power_w(world, room_id):
    return world.rooms[room_id]["heater_u"] * world.house["rooms"][room_id]["heater_kw"] * 1000


def step_heaters(world, physics):
    """Termostat: im dalej do nastawy, tym mocniej grzeje. Grzejnik dochodzi do tej mocy z bezwładnością."""
    band = physics["heater_band_c"]
    for room in world.rooms.values():
        if room["setpoint_c"] is None:  # pokój bez termostatu i grzejnika
            continue
        u_target = min(1.0, max(0.0, (room["setpoint_c"] - room["temp_c"]) / band))
        room["heater_u"] += physics["heater_inertia"] * (u_target - room["heater_u"])


def heat_flows_w(world, physics):
    """Moc cieplna Q [W] wpływająca do każdego pokoju (ujemna = pokój się wychładza).
    Liczona z temperatur z bieżącego kroku dla wszystkich pokoi naraz."""
    hall = world.house["hall"]
    t_out = world.weather["t_out_c"]
    g = world.weather["irradiance_w_m2"]
    door_ua = physics["door_open_ua_w_per_k"]
    q = {}
    for room_id, room in world.rooms.items():
        spec = world.house["rooms"][room_id]
        t = room["temp_c"]
        # straty przez ściany
        flow = physics["ua_w_per_k_per_m2"] * spec["area_m2"] * (t_out - t)
        # otwarte okno
        if room["window_open"]:
            flow += physics["window_open_ua_w_per_k"] * (t_out - t)
        # grzejnik, ludzie, słońce przez okno
        flow += heater_power_w(world, room_id)
        flow += physics["person_heat_w"] * len(room["occupants"])
        flow += physics["solar_gain_factor"] * g * spec["window_m2"] * blinds_fraction(room)
        q[room_id] = flow

    # Drzwi: każdy pokój łączy się tylko z korytarzem, door_korytarz to drzwi wejściowe.
    # Ciepło, które wypływa z pokoju, wpływa do korytarza (i odwrotnie), więc nic nie ginie.
    t_hall = world.rooms[hall]["temp_c"]
    for room_id, room in world.rooms.items():
        if room_id == hall or not room["door_open"]:
            continue
        exchange = door_ua * (t_hall - room["temp_c"])
        q[room_id] += exchange
        q[hall] -= exchange
    if world.rooms[hall]["door_open"]:
        q[hall] += door_ua * (t_out - t_hall)
    return q


def step_temperatures(world, physics, dt_s):
    """T(t+1) = T(t) + Q * dt / C, gdzie C to pojemność cieplna pokoju [J/K]."""
    q = heat_flows_w(world, physics)
    for room_id, room in world.rooms.items():
        capacity = physics["heat_capacity_j_per_k_per_m2"] * world.house["rooms"][room_id]["area_m2"]
        room["temp_c"] += q[room_id] * dt_s / capacity
