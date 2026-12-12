"""Zużycie energii i koszt w taryfie G12 (sekcja 5.6)."""
from world.thermal import heater_power_w

J_PER_KWH = 3.6e6


def is_cheap(hour, cheap_hours):
    """hour: godzina jako ułamek. Przedział [22, 6] przechodzi przez północ."""
    for start, end in cheap_hours:
        if start < end:
            if start <= hour < end:
                return True
        elif hour >= start or hour < end:
            return True
    return False


def device_power_w(world, physics):
    """Chwilowa moc każdego urządzenia [W]. Klucze takie jak w world.energy_kwh."""
    house = world.house
    power = {"base": physics["base_load_w"]}
    for room_id, room in world.rooms.items():
        spec = house["rooms"][room_id]
        if spec["heater_kw"] > 0:
            power[f"heater_{room_id}"] = heater_power_w(world, room_id)
        lamp = room["lamp"]
        power[f"light_{room_id}"] = lamp["brightness"] / 100 * spec["lamp_max_w"] if lamp["on"] else 0.0
        if spec["speaker"]:
            power[f"audio_{room_id}"] = house["audio_w"] if room["audio"]["on"] else 0.0
    return power


def step(world, physics, tariff, hour, dt_s):
    cheap = is_cheap(hour, tariff["cheap_hours"])
    world.tariff_zone = "cheap" if cheap else "peak"
    world.price_pln_kwh = tariff["price_cheap_pln_kwh"] if cheap else tariff["price_peak_pln_kwh"]

    for device, watts in device_power_w(world, physics).items():
        kwh = watts * dt_s / J_PER_KWH
        world.energy_kwh[device] += kwh
        world.energy_total_kwh += kwh
        world.cost_total_pln += kwh * world.price_pln_kwh
