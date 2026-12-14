"""Zdarzenia scenariusza (sekcja 3.3 specyfikacji) i szum komend głosowych (sekcja 7.3).

Każde zdarzenie ma godzinę "HH:MM". Przy wczytaniu zamieniamy ją na numer kroku od startu przebiegu.
Godzina wcześniejsza niż start oznacza następną dobę (scenariusz może przechodzić przez północ).
"""
from datetime import datetime

from clock import hhmm_to_minutes


def event_tick(event_time, start_time, minutes_per_tick):
    start = datetime.fromisoformat(start_time)
    start_min = start.hour * 60 + start.minute
    offset = (hhmm_to_minutes(event_time) - start_min) % (24 * 60)
    return offset // minutes_per_tick


class Scenario:
    def __init__(self, scen, minutes_per_tick, rng, noise):
        """noise: ten sam słownik, z którego korzystają czujniki. Operator może go zmienić w trakcie przebiegu."""
        self.rng = rng
        self.noise = noise
        self.by_tick = {}
        for event in scen["events"]:  # w obrębie kroku zachowujemy kolejność z pliku
            tick = event_tick(event["time"], scen["start_time"], minutes_per_tick)
            self.by_tick.setdefault(tick, []).append(event)

    def due(self, tick):
        return self.by_tick.get(tick, [])

    def noisy_text(self, text):
        """Błędy rozpoznawania mowy: każde słowo może zniknąć. Losujemy zawsze raz na słowo."""
        words = text.split()
        kept = [w for w in words if self.rng.random() >= self.noise["command_word_drop_prob"]]
        return " ".join(kept)


def apply_event(event, tick, world, residents, faults, weather, scenario):
    """Wykonuje jedno zdarzenie. Zwraca (typ zdarzenia w logu, pola) albo komendę do publikacji."""
    kind = event["type"]
    if kind == "command":
        text = scenario.noisy_text(event["text"])
        return "user_command", {
            "room": event["room"], "text": text, "text_original": event["text"],
            "source": "script", "speaker": event.get("speaker"), "expected": event.get("expected"),
            "accepted": True, "reason": "ok",
        }
    if kind == "fault":
        return "fault", faults.start(event["fault"], event["target"], event["duration_ticks"], tick)
    if kind == "set_activity":
        for rid in event["residents"]:
            residents.set_override(rid, event["activity"], event.get("room"), event["duration_ticks"])
    elif kind == "override_schedule":
        residents.set_override(event["resident"], event["activity"], event.get("room"), event["duration_ticks"])
    elif kind == "open_window":
        world.rooms[event["room"]]["window_open"] = True
        residents.open_windows.pop(event["room"], None)  # okno ze scenariusza nie zamyka się samo
    elif kind == "close_window":
        world.rooms[event["room"]]["window_open"] = False
        residents.open_windows.pop(event["room"], None)
    elif kind == "weather":
        weather.params.update(event["params"])
    return "scenario_event", {"event": event}
