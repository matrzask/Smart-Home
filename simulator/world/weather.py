"""Pogoda (sekcja 5.1 specyfikacji): temperatura zewnętrzna, zachmurzenie, deszcz, słońce."""
import math

from clock import hhmm_to_minutes


def value_at(steps, minute):
    """Wartość schodkowa: ostatni wpis z from <= teraz.
    Przed pierwszym wpisem obowiązuje ostatni wpis listy (z poprzedniej doby)."""
    current = steps[-1]["value"]
    for step in steps:
        if hhmm_to_minutes(step["from"]) <= minute:
            current = step["value"]
    return current


class Weather:
    def __init__(self, params, rng):
        # Kopia, bo zdarzenie scenariusza 'weather' może zmienić parametr w trakcie przebiegu.
        self.params = dict(params)
        self.rng = rng
        self.e = 0.0  # odchyłka losowa temperatury (proces AR(1))

    def step(self, world, clock, physics):
        """Krok pogody. Losujemy w każdym kroku, zawsze raz, żeby przebieg zależał tylko od seeda."""
        self.e = 0.98 * self.e + self.rng.gauss(0, self.params["ar_sd_c"])
        self.update(world, clock, physics)

    def update(self, world, clock, physics):
        """Liczy pogodę dla bieżącej chwili bez losowania (używane też raz przed startem przebiegu)."""
        p = self.params
        h = clock.hour()

        # Temperatura: sinusoida doby z maksimum o 15:00 plus odchyłka AR(1).
        t_out = p["t_mean_c"] + p["t_amp_c"] * math.sin(2 * math.pi * (h - 9) / 24) + self.e

        minute = clock.minute_of_day()
        cloud = value_at(p["cloud"], minute)
        rain = value_at(p["rain"], minute)

        # Nasłonecznienie: połówka sinusa między wschodem a zachodem, chmury zabierają do 75%.
        sunrise, sunset = hhmm_to_minutes(p["sunrise"]), hhmm_to_minutes(p["sunset"])
        if sunrise <= minute <= sunset:
            g = p["irradiance_max_w_m2"] * math.sin(math.pi * (minute - sunrise) / (sunset - sunrise))
            g *= 1 - 0.75 * cloud
        else:
            g = 0.0

        world.weather.update({
            "t_out_c": t_out,
            "cloud": cloud,
            "rain": rain,
            "irradiance_w_m2": g,
            "outdoor_lux": g * physics["daylight_lux_per_w_m2"],
        })
