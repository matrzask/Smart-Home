"""Przekonania agenta pokoju: co wnioskujemy z niepewnych odczytów.

Odczyty mają szum, giną, spóźniają się, a czujnik może się zaciąć albo zamilknąć. Każdy odczyt ma
krok pomiaru (tick), więc wszędzie liczymy krok pomiaru, a nie krok, w którym wiadomość doszła.
"""
from collections import deque
from statistics import median

from mas.base import in_window

OCCUPIED, EMPTY, NIGHT, MOVIE, UNKNOWN = "OCCUPIED", "EMPTY", "NIGHT", "MOVIE", "UNKNOWN"
DELAY_SAMPLES = 7  # z tylu ostatnich odczytów liczymy typowe opóźnienie


class SensorBelief:
    """Ostatnia wartość jednego czujnika, jej wiek i stan czujnika. p: sekcja mas.beliefs configu."""

    def __init__(self, p):
        self.p = p
        self.last = None      # (krok pomiaru, wartość) najnowszego pomiaru
        self.first_seen = None  # krok, od którego czekamy na odczyty
        self.repeats = 0      # ile ostatnich odczytów z rzędu było identycznych
        self.delays = deque(maxlen=DELAY_SAMPLES)

    def add(self, value, tick, now):
        """Zwraca False dla odczytu spóźnionego albo powtórzonego: nie może nadpisać nowszego."""
        if self.last and tick <= self.last[0]:
            return False
        self.delays.append(max(0, (now if now is not None else tick) - tick))
        self.repeats = self.repeats + 1 if self.last and self.last[1] == value else 1
        self.last = (tick, value)
        return True

    def value(self):
        return self.last[1] if self.last else None

    def age(self, now):
        """Ile kroków ma najnowszy pomiar. None, gdy nie było żadnego."""
        return now - self.last[0] if self.last else None

    def delay(self):
        """Typowe opóźnienie. Mediana, żeby jedna spóźniona wiadomość nic nie zmieniała."""
        return int(median(self.delays)) if self.delays else 0

    def silence(self, now):
        """Od ilu kroków czujnik milczy, ponad swoje typowe opóźnienie. Gdy wszystkie odczyty przychodzą
        3 kroki później, to nie jest awaria."""
        if self.first_seen is None:
            self.first_seen = now
        return now - (self.last[0] + self.delay() if self.last else self.first_seen)

    def status(self, now):
        silence = self.silence(now)
        if silence > self.p["offline_ticks"]:
            return "offline"
        if silence > self.p["stale_ticks"] or self.last is None:
            return "stale"
        return "ok"


class NoisyBelief(SensorBelief):
    """Czujnik z szumem (temperatura, światło): prawdziwy nigdy nie powtarza wielu identycznych odczytów."""

    def status(self, now):
        status = super().status(now)
        # 0 lx w nocy to wyjątek: szum światła jest proporcjonalny, więc zero powtarza się zawsze
        if status == "ok" and self.repeats >= self.p["freeze_repeats"] and self.value() != 0:
            return "frozen"
        return status


class TempBelief(NoisyBelief):
    """Temperatura wygładzona z ostatnich temp_window odczytów.

    Średnia bez najmniejszego i największego odczytu, a nie mediana: szum czujnika jest gaussowski,
    bez pojedynczych skoków, i wtedy ta średnia waha się mniej (dla 7 odczytów z szumem 0,3 °C
    ok. 0,12 °C wobec 0,14 °C). Odrzucenie skrajnych i tak chroni przed jednym dziwnym odczytem.
    """

    def __init__(self, p):
        super().__init__(p)
        self.window = deque(maxlen=p["temp_window"])

    def add(self, value, tick, now):
        previous, was_frozen = self.last, self.repeats >= self.p["freeze_repeats"]
        if not super().add(value, tick, now):
            return False
        # po odmrożeniu i po długiej ciszy stare odczyty nic już nie mówią o obecnej temperaturze
        if (was_frozen and self.repeats == 1) or (previous and tick - previous[0] > self.p["offline_ticks"]):
            self.window.clear()
        self.window.append(value)
        return True

    def value(self):
        if not self.window:
            return None
        values = sorted(self.window)
        if len(values) > 2:
            values = values[1:-1]
        return sum(values) / len(values)


class OccupancyBelief:
    """Prawdopodobieństwo p, że ktoś jest w pokoju: filtr Bayesa z dwoma stanami (ktoś jest / pusto).

    Każdy krok to dwa działania:
      1. predykcja: ktoś mógł wejść albo wyjść. Każde przejście prowadzi przez korytarz, więc gdy był tam
         ruch, p mocno zbliża się do 0,5, a gdy była cisza, prawie się nie zmienia,
      2. poprawka z czujnika ruchu: p rośnie po ruchu i maleje po ciszy, tym słabiej, im rzadziej rusza się
         osoba w pokoju (śpiąca prawie wcale, więc cisza w nocy niewiele znaczy).

    Odczyty bywają spóźnione, dlatego filtr pamięta p sprzed kilku kroków (base) i za każdym razem
    przelicza ostatnie kroki od nowa. Spóźniony odczyt trafia wtedy na swoje miejsce w czasie.
    """

    def __init__(self, p):
        self.p = p
        self.base, self.done = 0.5, None  # p po kroku done; wcześniejszych kroków już nie ruszamy
        self.motion, self.hall, self.rate = {}, {}, {}  # krok pomiaru -> wartość
        self.mode = UNKNOWN               # UNKNOWN, OCCUPIED albo EMPTY

    def update(self, last, motion_rate):
        """Zwraca p po kroku pomiaru last. motion_rate: jak często osoba w tym pokoju uruchamia czujnik."""
        if self.done is None:
            self.done = last - 1
        for tick in range(self.done + 1, last + 1):
            self.rate.setdefault(tick, motion_rate)  # tryb z tamtej chwili, nie z dzisiejszej
        while self.done < last - self.p["stale_ticks"]:
            self.done += 1
            self.base = self._step(self.base, self.done)
            for readings in (self.motion, self.hall, self.rate):
                readings.pop(self.done - 1, None)
        p = self.base
        for tick in range(self.done + 1, last + 1):
            p = self._step(p, tick)
        return p

    def _step(self, p, tick):
        hall = [self.hall.get(tick), self.hall.get(tick - 1)]
        # dwa kolejne odczyty korytarza zginęły: nie wiemy, czy ktoś przeszedł, więc zakładamy, że mógł
        passed = any(hall) or hall == [None, None]
        move = self.p["move_prob_hall_motion" if passed else "move_prob_hall_quiet"]
        p = p * (1 - move) + (1 - p) * move
        if tick not in self.motion:
            return p  # brak odczytu: sama predykcja
        occupied, empty = self.rate[tick], self.p["motion_if_empty"]
        if not self.motion[tick]:
            occupied, empty = 1 - occupied, 1 - empty
        return p * occupied / (p * occupied + (1 - p) * empty)

    def decide(self, p, known):
        """Dwa progi: pomiędzy nimi zostaje poprzedni tryb, żeby pokój nie migotał. known: czujnik działa."""
        if not known:
            self.mode = UNKNOWN
        elif p > self.p["occupied_above"]:
            self.mode = OCCUPIED
        elif p < self.p["empty_below"]:
            self.mode = EMPTY
        return self.mode


class HallBelief(OccupancyBelief):
    """Korytarz: nikt tam nie przebywa, więc jest zajęty tylko tuż po ruchu (2 ostatnie kroki)."""

    def update(self, last, motion_rate):
        for tick in [t for t in self.motion if t < last - 1]:
            del self.motion[tick]
        return 1 - self.p["motion_if_empty"] if any(self.motion.values()) else self.p["motion_if_empty"]


def room_mode(base, minute, scene, night):
    """Tryb pokoju z obecności (base), sceny i pory. Film wygrywa z nocą, bo domownik sam o niego poprosił.
    night: {"from", "to"} z configu albo None, gdy w tym pokoju nikt nie śpi."""
    if base == OCCUPIED:
        if scene == MOVIE:
            return MOVIE
        if is_night(minute, night):
            return NIGHT
    return base


def is_night(minute, night):
    return bool(night) and minute is not None and in_window(minute, night["from"], night["to"])
