"""Czas symulacji, typ dnia i tempo w czasie rzeczywistym."""
from datetime import datetime, timedelta

MIN_SPEED, MAX_SPEED = 0.1, 20.0


def hhmm_to_minutes(text):
    """'20:30' -> 1230 (minuta doby). '24:00' -> 1440, używane jako koniec ostatniego bloku planu."""
    h, m = text.split(":")
    return int(h) * 60 + int(m)


class Clock:
    def __init__(self, start_time, minutes_per_tick):
        self.tick = 0
        self.sim_time = datetime.fromisoformat(start_time)
        self.minutes_per_tick = minutes_per_tick
        self.paused = False
        self.speed_factor = 1.0

    def advance(self):
        self.tick += 1
        self.sim_time += timedelta(minutes=self.minutes_per_tick)

    def iso(self):
        return self.sim_time.isoformat()

    def day_type(self):
        # weekday(): 0 = poniedziałek ... 5 = sobota, 6 = niedziela
        return "weekend" if self.sim_time.weekday() >= 5 else "weekday"

    def minute_of_day(self):
        return self.sim_time.hour * 60 + self.sim_time.minute

    def hour(self):
        """Godzina jako ułamek, np. 15:30 -> 15.5 (do wzorów pogody)."""
        return self.minute_of_day() / 60

    def set_speed(self, factor):
        """Zmienia tylko długość kroku w czasie rzeczywistym, nie fizykę.
        Wartość spoza zakresu albo nie-liczba: nic nie zmieniamy, zwracamy False (komenda odrzucona)."""
        if isinstance(factor, bool) or not isinstance(factor, (int, float)):
            return False
        if not MIN_SPEED <= factor <= MAX_SPEED:
            return False
        self.speed_factor = float(factor)
        return True

    def real_seconds_per_tick(self, tick_real_seconds):
        return tick_real_seconds / self.speed_factor
