"""Rolety (sekcja 5.3) i natężenie światła w pomieszczeniach (sekcja 5.2)."""

MAX_LUX = 2000


def blinds_fraction(room):
    """Jaka część okna jest odsłonięta (0..1). Pokój bez rolet: okno zawsze odsłonięte."""
    return 1.0 if room["blinds_pos"] is None else room["blinds_pos"] / 100


def step_blinds(world, physics):
    """Rolety jadą do celu z ograniczoną prędkością (domyślnie 10% na krok)."""
    speed = physics["blinds_speed_pct_per_tick"]
    for room in world.rooms.values():
        if room["blinds_pos"] is None:
            continue
        diff = room["blinds_target"] - room["blinds_pos"]
        room["blinds_pos"] += max(-speed, min(speed, diff))


def update_lux(world, physics):
    outdoor_lux = world.weather["outdoor_lux"]
    for room_id, room in world.rooms.items():
        spec = world.house["rooms"][room_id]
        # Światło dzienne: im większe okno względem podłogi, tym jaśniej.
        lux_day = (outdoor_lux * (spec["window_m2"] / spec["area_m2"])
                   * physics["daylight_transmission"] * blinds_fraction(room))
        lamp = room["lamp"]
        lux_lamp = lamp["brightness"] / 100 * spec["lamp_max_lux"] if lamp["on"] else 0.0
        room["lux"] = min(MAX_LUX, max(0.0, lux_day + lux_lamp))
