# Symulator środowiska Smart Home

Symulator mieszkania z rodziną trzech osób, w którym działają dwa warianty systemu wieloagentowego:
klasyczny MAS (reguły) i MAS z LLM. Symulator odtwarza fizykę domu (temperatura, światło, energia),
zachowanie mieszkańców i zakłócenia czujników, a z agentami komunikuje się wyłącznie przez broker MQTT.

Część projektu „Obliczenia rozpowszechnione” (AGH, 2026/27). Autor części: Jakub Sikora.

- Interfejs (tematy MQTT, czujniki, aktuatory): [`contracts/api.md`](../contracts/api.md)
- Wszystkie dane są syntetyczne.

---

## Spis treści

1. [Szybki start](#1-szybki-start)
2. [Uruchamianie i opcje](#2-uruchamianie-i-opcje)
3. [Sterowanie czasem](#3-sterowanie-czasem)
4. [Konfiguracja](#4-konfiguracja)
5. [Scenariusze](#5-scenariusze)
6. [Jak działa symulator](#6-jak-działa-symulator)
7. [Zakłócenia i awarie](#7-zakłócenia-i-awarie)
8. [Powtarzalność](#8-powtarzalność)
9. [Log przebiegu](#9-log-przebiegu)
10. [Struktura kodu i testy](#10-struktura-kodu-i-testy)
11. [Ograniczenia modelu](#11-ograniczenia-modelu)

---

## 1. Szybki start

Wymagania: Python 3.10+, Docker (albo dowolny broker MQTT na `localhost:1883`).

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d                                   # broker MQTT (Mosquitto)

python simulator/sim.py --seed 1 --run-id demo
```

Symulator startuje z domyślnym scenariuszem (`config/sim.json`), publikuje dane co krok
i zapisuje przebieg do `runs/demo/events.jsonl`. Agenci i wizualizator uruchamiani są w osobnych
terminalach (patrz główne README projektu).

Szybki test bez brokera i agentów (cały przebieg w kilka sekund):

```bash
python simulator/sim.py --offline --seed 1 --run-id test
```

---

## 2. Uruchamianie i opcje

```bash
python simulator/sim.py [opcje]
```

| Opcja | Domyślnie | Opis |
|---|---|---|
| `--config` | `config/sim.json` | plik parametrów przebiegu |
| `--scenario` | z configu | plik scenariusza, np. `scenarios/awaria_czujnika.json` |
| `--seed` | z configu | ziarno losowości – ten sam seed daje ten sam świat |
| `--run-id` | `seed<N>_<data>` | nazwa katalogu w `runs/` |
| `--tick-real-seconds` | `2.0` | czas rzeczywisty jednego kroku |
| `--offline` | wyłączone | bez MQTT, bez opóźnień w czasie rzeczywistym (testy, strojenie) |
| `--broker`, `--port` | `localhost`, `1883` | adres brokera MQTT |
| `--runs-dir` | `runs` | katalog na wyniki |

Seria przebiegów do ewaluacji (wyniki podajemy jako średnią z co najmniej 5 seedów):

```bash
for s in 1 2 3 4 5; do
  python simulator/sim.py --scenario scenarios/wieczor_filmowy.json --seed $s --run-id film_s$s
done
```

Katalog `runs/` nie jest commitowany.

---

## 3. Sterowanie czasem

- **1 krok = 1 minuta** czasu symulacji.
- Domyślnie krok trwa **2 s** czasu rzeczywistego, dzięki czemu agent z LLM zwykle zdąży odpowiedzieć
  w tym samym albo następnym kroku. Symulacja nie czeka na agentów; spóźnienie akcji jest logowane.
- W trakcie działania symulatorem steruje się przez temat `or/sim/control`:

| Komenda | Efekt |
|---|---|
| `{"cmd": "pause"}` | zatrzymanie symulacji |
| `{"cmd": "resume"}` | wznowienie |
| `{"cmd": "speed", "factor": 4}` | 4× szybciej (zakres 0.1–20) |

Przykład z linii poleceń:

```bash
mosquitto_pub -t or/sim/control -m '{"cmd": "speed", "factor": 4}'
```

Zmiana tempa wpływa tylko na czas rzeczywisty – fizyka i losowania pozostają takie same.

---

## 4. Konfiguracja

Wszystkie liczby są w plikach JSON, nie w kodzie. Pełna scalona konfiguracja przebiegu jest zapisywana
w `runs/<run_id>/config.json`.

### `config/sim.json` – przebieg

| Klucz | Domyślnie | Znaczenie |
|---|---|---|
| `seed` | 1 | ziarno losowości |
| `scenario` | `scenarios/wieczor_filmowy.json` | scenariusz |
| `minutes_per_tick` | 1 | minuty symulacji na krok |
| `tick_real_seconds` | 2.0 | sekundy rzeczywiste na krok |
| `publish_viewer_state` | true | publikacja pełnego stanu dla wizualizatora |
| `noise.temp_sd_c` | 0.3 | szum czujnika temperatury [°C] |
| `noise.lux_rel_sd` | 0.05 | względny szum czujnika światła |
| `noise.dropout_prob` | 0.02 | prawdopodobieństwo zgubienia próbki |
| `noise.delay_ticks` | 0 | opóźnienie odczytów [kroki] |
| `noise.pir_detect_prob` | 0.95 | czujnik ruchu wykrywa poruszającą się osobę |
| `noise.pir_false_prob` | 0.01 | fałszywy alarm czujnika ruchu w pustym pokoju |
| `noise.command_word_drop_prob` | 0.0 | gubienie słów w komendzie głosowej (błędy rozpoznawania mowy) |
| `random_faults.prob_per_tick` | 0.0 | szansa na losową awarię w kroku (0 = wyłączone) |
| `random_faults.duration_ticks` | [30, 120] | czas trwania losowej awarii [kroki] |
| `random_faults.types` | wszystkie | rodzaje losowanych awarii |
| `tariff` | G12 | strefy tanie 22–6 i 13–15; ceny 0,65 / 1,10 PLN/kWh (syntetyczne) |
| `physics.*` | – | parametry modelu cieplnego i świetlnego (sekcja 6) |

### `config/house.json` – dom i mieszkańcy

| Pomieszczenie | m² | Okno m² | Rolety | Głośnik | Grzejnik kW | Lampa (lx / W) |
|---|---|---|---|---|---|---|
| salon | 25 | 3.0 | tak | tak | 2.0 | 300 / 60 |
| kuchnia | 12 | 1.5 | tak | tak | 1.0 | 400 / 40 |
| sypialnia | 14 | 1.5 | tak | nie | 1.2 | 200 / 40 |
| pokoj_dziecka | 12 | 1.5 | tak | tak | 1.0 | 300 / 40 |
| lazienka | 6 | – | nie | nie | 0.8 | 300 / 20 |
| korytarz | 8 | – | nie | nie | – | 150 / 15 |

Każdy pokój ma drzwi do korytarza (`door_<pokój>`), `door_korytarz` to drzwi wejściowe.

Mieszkańcy (liczba i profile do zmiany w pliku):

| Osoba | Preferowana temp. dzień / wieczór / noc | Dzień roboczy |
|---|---|---|
| `rodzic_1` | 21 / 22 / 19 °C | poza domem 7:30–16:30 |
| `rodzic_2` | 22 / 23 / 19,5 °C | poza domem 8:00–17:30 |
| `dziecko` | 22 / 22 / 20 °C | szkoła 7:45–14:30, sen od 20:30 |

---

## 5. Scenariusze

Scenariusz (`scenarios/*.json`) ustala datę i godzinę startu, długość, pogodę i zdarzenia.

| Scenariusz | Czas | Co sprawdza |
|---|---|---|
| `poranek_wyjscie` | pon. 6:00–9:30 | pobudka, wyjście wszystkich, zapomniane światła, obniżenie temperatury |
| `wieczor_filmowy` | pon. 17:00–23:00 | komenda „Przygotuj dom na wieczór filmowy” o 20:00, konflikt preferencji rodziców |
| `mrozny_sloneczny_dzien` | sob. 9:00–16:00 | −10 °C i słońce: rolety a ogrzewanie, dogrzewanie w tańszej strefie G12 |
| `niespodziewany_powrot` | pon. 12:00–18:00 | dziecko wraca wcześniej do wychłodzonego domu |
| `awaria_czujnika` | pon. 16:00–23:00 | zamrożony czujnik temperatury, wyłączony czujnik ruchu, opóźnienia odczytów |

Dostępne typy zdarzeń: `command` (komenda głosowa z oczekiwanym efektem), `fault` (awaria),
`set_activity`, `override_schedule` (zmiana planu mieszkańca), `open_window` / `close_window`,
`weather` (zmiana pogody).

Przykład komendy z oczekiwanym efektem (oczekiwany efekt trafia tylko do logu, agenci go nie widzą):

```json
{"time": "20:00", "type": "command", "room": "salon", "speaker": "rodzic_1",
 "text": "Przygotuj dom na wieczór filmowy",
 "expected": {"deadline_ticks": 5,
              "light_salon": {"brightness": [0, 30]},
              "blinds_salon": [0, 10],
              "audio_salon": {"on": true, "scene": "movie"}}}
```

Własny scenariusz: skopiuj istniejący plik, zmień zdarzenia i uruchom z `--scenario`.

---

## 6. Jak działa symulator

### Architektura

```
            or/actuators/+/set          or/sim/control
 agenci ─────────────────────┐        ┌───────────── wizualizator
                             ▼        ▼
                    ┌──────────────────────────┐
                    │        SYMULATOR         │
                    │  akcje → mieszkańcy →    │──► runs/<id>/events.jsonl
                    │  fizyka → czujniki       │
                    └──────────────────────────┘
                     │ or/sensors/*        │ or/viewer/state
                     │ or/user/command     ▼
                     │ or/clock        wizualizator (prawdziwy stan)
                     ▼
                  agenci (tylko pomiary z zakłóceniami)
```

### Kolejność w każdym kroku

1. Obsługa pauzy i zmiany tempa.
2. Zastosowanie akcji agentów odebranych od poprzedniego kroku (z walidacją).
3. Zdarzenia scenariusza (komendy, awarie, okna, pogoda).
4. Ruch i działania mieszkańców.
5. Fizyka: pogoda → rolety → ogrzewanie → temperatura → światło → energia i koszt.
6. Zapis prawdziwego stanu do logu.
7. Publikacja zegara, czujników (z zakłóceniami), komend i stanu dla wizualizatora.

### Mieszkańcy

Każda osoba ma plan dnia złożony z bloków (sen, poranek, poza domem, wieczór) z rozkładem
prawdopodobieństwa pokoi. Granice bloków przesuwają się codziennie losowo (ok. ±10 min).
Ruch między pokojami to łańcuch Markowa; przejście otwiera drzwi. Osoba może siedzieć bez ruchu,
czego czujnik ruchu nie wykrywa. Mieszkańcy działają też sami:

- zmieniają nastawę termostatu, gdy przez 30 min jest im za zimno lub za ciepło,
- otwierają okno, gdy jest za ciepło,
- włączają światło w ciemnym pokoju i czasem zapominają je wyłączyć.

To źródło sygnału o nawykach i realistycznych zakłóceń kontekstu.

### Temperatura (model RC)

Dla każdego pokoju bilans mocy cieplnej:

```
Q = UA·(T_zewn − T) + okno_otwarte·UA_okna·(T_zewn − T) + Σ drzwi_otwarte·UA_drzwi·(T_sąsiada − T)
    + moc_grzejnika + 100 W · liczba_osób + 0,6 · nasłonecznienie · pow_okna · odsłonięcie_rolet
T(t+1) = T(t) + Q · Δt / C
```

`C` (pojemność cieplna) i `UA` (straty) są proporcjonalne do powierzchni pokoju. Grzejnik dąży do mocy
wynikającej z różnicy między nastawą a temperaturą (pasmo 0,3 °C) z bezwładnością. Jak prawdziwa głowica
termostatyczna, w mróz utrzymuje temperaturę ok. 0,2–0,3 °C poniżej nastawy. Przykładowo salon bez
ogrzewania przy 0 °C na zewnątrz traci ok. 0,06 °C na minutę.

### Światło

Światło dzienne zależy od pory dnia (wschód i zachód słońca w scenariuszu), zachmurzenia, wielkości okna
i położenia rolet. Do tego dochodzi lampa: jasność × maksymalne natężenie. Rolety przesuwają się o 10% na minutę.

### Energia i koszt

Zużycie liczone osobno dla każdego grzejnika, lampy i głośnika oraz stałego obciążenia bazowego (50 W).
Koszt = kWh × cena bieżącej strefy taryfy G12.

### Akcje agentów

Każda akcja jest walidowana. Niepoprawna zostaje odrzucona z powodem (`out_of_range`, `no_such_device`,
`invalid_value`, `unknown_room`, …) i zapisana w logu z `accepted: false`. Dla poprawnych symulator
zapisuje także opóźnienie: ile kroków po wysłaniu akcja została zastosowana.

---

## 7. Zakłócenia i awarie

| Zakłócenie | Gdzie | Parametr |
|---|---|---|
| szum Gaussa | temperatura, natężenie światła | `noise.temp_sd_c`, `noise.lux_rel_sd` |
| gubienie próbek | wszystkie czujniki | `noise.dropout_prob` |
| opóźnienie | wszystkie czujniki (lub wybrane w scenariuszu) | `noise.delay_ticks` |
| pominięcie i fałszywy alarm | czujnik ruchu | `noise.pir_detect_prob`, `noise.pir_false_prob` |
| przekłamanie kontaktronu | drzwi, okna | `noise.contact_flip_prob` |
| rzadkie odczyty | pogoda (co 15 min, jak z API) | `weather_update_ticks` |
| błędy rozpoznawania mowy | komendy głosowe | `noise.command_word_drop_prob` |

Awarie mają dwa źródła:

- **scenariusz** (zdarzenie `fault`): awaria zawsze w tym samym miejscu i czasie, niezależnie od seeda.
  Tak testujemy odporność agentów, bo oba warianty MAS dostają identyczne warunki.
- **losowe** (`random_faults` w `config/sim.json`): domyślnie wyłączone. Po ustawieniu `prob_per_tick > 0`
  symulator w każdym kroku może zepsuć losowy czujnik albo aktuator na 30–120 kroków. Miejsce i czas zależą
  od seeda, więc dla danego seeda oba warianty MAS dostają te same awarie. Do osobnych eksperymentów
  z odpornością; w podstawowych scenariuszach zostają wyłączone, żeby nie zaciemniać wyników.

Rodzaje awarii:

| Awaria | Efekt |
|---|---|
| `sensor_freeze` | czujnik powtarza ostatnią wartość |
| `sensor_offline` | czujnik nic nie publikuje |
| `actuator_stuck` | rozkaz przyjęty, ale bez efektu |

---

## 8. Powtarzalność

Każda losowa część świata ma osobny generator liczb losowych, wyprowadzony z seeda:
pogoda, mieszkańcy, czujniki, awarie, komendy. W efekcie:

- ten sam seed i scenariusz → ten sam przebieg pogody, mieszkańców, szumu i awarii,
- akcje agentów nie zmieniają zachowania mieszkańców,
- klasyczny MAS i MAS z LLM są porównywane na identycznym świecie; różnice w stanie wynikają tylko z ich decyzji.

Czas odpowiedzi agentów przez sieć może się różnić między przebiegami, dlatego wyniki podajemy
jako średnią i rozrzut z kilku seedów.

---

## 9. Log przebiegu

`runs/<run_id>/events.jsonl` – jeden obiekt JSON na linię:

| `type` | Zawartość |
|---|---|
| `run_start` | seed, scenariusz, pełna konfiguracja |
| `state` | prawdziwy stan świata w danym kroku |
| `sensor` | wartość prawdziwa i zmierzona, czy zgubiona, opóźnienie, aktywna awaria |
| `action` | akcja agenta, czy przyjęta, powód, opóźnienie w krokach |
| `resident_action` | działanie mieszkańca (termostat, okno, światło) |
| `user_command` | tekst komendy, źródło, oczekiwany efekt |
| `fault` | początek i koniec awarii, źródło (`scenario` albo `random`) |
| `sim_control` | pauza, wznowienie, zmiana tempa |
| `run_end` | łączna energia [kWh] i koszt [PLN] |

Metryki liczone są z tego logu w `eval/`. Wizualizator może też odtwarzać z niego zapisane przebiegi
(format zdarzenia `state` jest taki sam jak wiadomości na `or/viewer/state`).

---

## 10. Struktura kodu i testy

```
simulator/
  sim.py            pętla główna, CLI, MQTT, tryb offline
  config.py         wczytanie i scalenie konfiguracji
  clock.py          czas symulacji, pauza, tempo
  rng.py            osobne generatory losowe
  world/            house, weather, light, thermal, energy, residents
  sensors.py        odczyty i zakłócenia
  faults.py         awarie
  actuators.py      walidacja i wykonanie akcji
  scenario.py       zdarzenia scenariusza
  logger.py         zapis events.jsonl
config/             sim.json, house.json
scenarios/          scenariusze testowe
tests/              testy (pytest)
```

Logika świata nie zależy od MQTT, więc da się ją testować bez brokera.

```bash
pip install pytest
pytest tests/
```

Testy sprawdzają m.in. determinizm (ten sam seed → identyczny log), niezależność mieszkańców
od poziomu szumu, sensowność fizyki, wszystkie przypadki odrzucenia akcji, gubienie i opóźnianie
odczytów oraz poprawność planów dnia.

---

## 11. Ograniczenia modelu

- Model cieplny jest uproszczony (jeden węzeł na pokój, brak masy termicznej ścian osobno od powietrza);
  daje sensowne rzędy wielkości, a jego celem jest porównanie wariantów MAS, nie projektowanie budynku.
- Wilgotność i CO₂ nie są modelowane.
- Kolor światła i scena audio nie wpływają na fizykę – są tylko zapisywane i pokazywane.
- Ceny prądu to syntetyczna taryfa dwustrefowa, nie rzeczywiste stawki.
- Mieszkańcy są syntetyczni; ich zachowanie wynika z planów i prawdopodobieństw w `house.json`.
