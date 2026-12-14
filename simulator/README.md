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
3. [Sterowanie na żywo](#3-sterowanie-na-żywo)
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

Szybki test bez brokera i agentów (cały przebieg trwa poniżej sekundy):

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

## 3. Sterowanie na żywo

- **1 krok = 1 minuta** czasu symulacji.
- Domyślnie krok trwa **2 s** czasu rzeczywistego, dzięki czemu agent z LLM zwykle zdąży odpowiedzieć
  w tym samym albo następnym kroku. Symulacja nie czeka na agentów; spóźnienie akcji jest logowane.
- W trakcie działania symulatorem steruje się przez temat `or/sim/control`:

| Komenda | Efekt |
|---|---|
| `{"cmd": "pause"}` | zatrzymanie symulacji |
| `{"cmd": "resume"}` | wznowienie |
| `{"cmd": "speed", "factor": 4}` | 4× szybciej (zakres 0.1–20) |
| `{"cmd": "fault", "fault": "sensor_freeze", "target": "temp_salon", "duration_ticks": 30}` | awaria na 30 kroków (rodzaje awarii w sekcji 7) |
| `{"cmd": "noise", "params": {"temp_sd_c": 0.6, "dropout_prob": 0.1, "delay_ticks": 3}}` | zmiana szumu od tego miejsca do końca przebiegu |

Przykład z linii poleceń (mosquitto_pub jest w kontenerze brokera):

```bash
docker compose exec broker mosquitto_pub -t or/sim/control -m '{"cmd": "speed", "factor": 4}'
```

Zakłócenie na żywo, np. wyłączenie czujnika ruchu w salonie na 20 minut:

```bash
docker compose exec broker mosquitto_pub -t or/sim/control \
  -m '{"cmd": "fault", "fault": "sensor_offline", "target": "motion_salon", "duration_ticks": 20}'
```

W `noise` podaje się tylko zmieniane parametry, pod nazwami z `noise.*` w sekcji 4. Reszta zostaje bez zmian.
Przykład: gorsze warunki na demo.

```bash
docker compose exec broker mosquitto_pub -t or/sim/control \
  -m '{"cmd": "noise", "params": {"temp_sd_c": 0.6, "dropout_prob": 0.1, "delay_ticks": 3}}'
```

Po zmianie opóźnienia żaden odczyt nie ginie. Te, które już czekają na wysłanie, wychodzą w swoim pierwotnym
terminie, więc po skróceniu opóźnienia starszy odczyt może przyjść po nowszym (agent poznaje to po `tick`).
Opóźnienia wybranych czujników ze scenariusza (`sensor_delay`) zostają.

Komenda działa od następnego kroku. Błędna komenda nic nie zmienia (w `noise` jeden zły parametr odrzuca
całość) i trafia do logu jako `sim_control` z `accepted: false` i powodem `<kod>:<czego dotyczy>`:

| `reason` | Kiedy |
|---|---|
| `invalid_json` | zły JSON albo nie obiekt |
| `unknown_cmd:<nazwa>` | nieznana komenda (`unknown_cmd:null`, gdy nie ma pola `cmd`) |
| `invalid_value:factor` | tempo nie jest liczbą |
| `out_of_range:factor` | tempo spoza 0.1–20 |
| `unknown_fault:<nazwa>` | nieznany rodzaj awarii |
| `unknown_target:<nazwa>` | nie ma takiego czujnika (dla `sensor_*`) albo aktuatora (dla `actuator_stuck`) |
| `invalid_value:duration_ticks` | czas awarii nie jest liczbą całkowitą ≥ 1 |
| `target_busy:<nazwa>` | to urządzenie ma już awarię |
| `invalid_value:params` | `params` nie jest obiektem albo jest pusty |
| `invalid_value:<parametr>` | nieznany parametr szumu, nie-liczba albo ułamkowe `delay_ticks` |
| `out_of_range:<parametr>` | wartość ujemna albo prawdopodobieństwo powyżej 1 |

Zmiana tempa wpływa tylko na czas rzeczywisty. Fizyka i losowania pozostają takie same.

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
| `weather_update_ticks` | 15 | co ile kroków publikowana jest pogoda |
| `contact_heartbeat_ticks` | 10 | co ile kroków drzwi i okna publikują stan bez zmiany |
| `max_action_age_ticks` | 5 | ile kroków rozkaz agenta jest ważny; starszy jest odrzucany (`stale_command:tick`) |
| `noise.temp_sd_c` | 0.3 | szum czujnika temperatury [°C] |
| `noise.lux_rel_sd` | 0.05 | względny szum czujnika światła |
| `noise.dropout_prob` | 0.02 | prawdopodobieństwo zgubienia próbki |
| `noise.delay_ticks` | 0 | opóźnienie odczytów [kroki] |
| `noise.pir_detect_prob` | 0.95 | czujnik ruchu wykrywa poruszającą się osobę |
| `noise.pir_false_prob` | 0.01 | fałszywy alarm czujnika ruchu w pustym pokoju |
| `noise.contact_flip_prob` | 0.001 | przekłamanie czujnika drzwi lub okna |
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

Stan początkowy (`initial_state`): 20,5 °C, nastawy 21 °C, rolety odsłonięte, okna zamknięte,
drzwi otwarte oprócz łazienki i wejściowych. Lampy są zgaszone, ale kto na starcie nie śpi i jest
w ciemnym pokoju, ma już zapalone światło.

Sekcja `behavior` zawiera stałe zachowań mieszkańców: kiedy zmieniają termostat, otwierają okno,
zapalają i gaszą światło, jak bardzo przesuwa się ich plan dnia. `activity_params` mówi, jak często
osoba w danej aktywności się rusza i zmienia pokój.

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

Każde zdarzenie ma `time` ("HH:MM") i `type`. Godzina wcześniejsza niż start oznacza następną dobę.
Zdarzenie poza czasem trwania scenariusza jest błędem konfiguracji.

| `type` | Pola | Efekt |
|---|---|---|
| `command` | `room`, `text`, `speaker`, `expected` | komenda głosowa na `or/user/command` |
| `fault` | `fault`, `target`, `duration_ticks` | awaria czujnika lub aktuatora |
| `set_activity` | `residents`, `activity`, `room`, `duration_ticks` | wymusza aktywność i pokój kilku osobom |
| `override_schedule` | `resident`, `activity`, `room`, `duration_ticks` | zmienia plan jednej osoby (np. wcześniejszy powrót) |
| `open_window`, `close_window` | `room` | okno otwarte do zdarzenia `close_window` |
| `weather` | `params` | zmienia parametry pogody od tej chwili, np. `{"t_mean_c": -15}` |

Scenariusz może też zmienić szum na czas przebiegu (`"noise": {"delay_ticks": 2}`)
i opóźnić wybrane czujniki (`"sensor_delay": {"temp_salon": 3}`). Nadpisać da się każdy parametr `noise.*`
i `random_faults.*` (`"random_faults": {"prob_per_tick": 0.01}`), reszta zostaje z `config/sim.json`. `initial_state` nadpisuje
stan początkowy całego domu albo pojedynczych pokoi (`"rooms": {"salon": {"window_open": true}}`).
W pokoju można ustawić tylko urządzenie, które w nim jest. Okno w łazience albo termostat w korytarzu
to błąd konfiguracji.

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
                     │ or/sensors/*        │ sim/truth/state
                     │ or/actuators/+/ack  │
                     │ or/user/command     ▼
                     │ or/clock        wizualizator (prawdziwy stan)
                     ▼
                  agenci (tylko pomiary z zakłóceniami)
```

Prawdziwy stan domu idzie na `sim/truth/state`, poza drzewem `or/`. Agent, który zasubskrybuje `or/#`,
nie dostanie więc przez pomyłkę prawdy, której nie może znać.

Zamiast brokera można podać własny transport: `sim.run(args, transport=f)`, gdzie `f(inbox, run_id)` zwraca
obiekt z metodami `publish(topic, payload, qos=0)` i `close()`. Wiadomości od agentów wkłada się przez
`inbox.add(temat, bajty)`. Taki przebieg nie czeka w czasie rzeczywistym. Korzysta z tego `agents/mas/local_bus.py`
(testy i ewaluacja), a log ma ten sam format co z MQTT.

### Kolejność w każdym kroku

1. Komendy z `or/sim/control`: pauza, tempo, awaria i szum na żywo.
2. Zapis rozmów agentów odebranych od poprzedniego kroku (`or/agents/+/msg`, `or/agents/+/status`).
   Symulator tylko je zapisuje, na nic nie wpływają.
3. Zastosowanie akcji agentów odebranych od poprzedniego kroku (z walidacją) i odpowiedź na każdą.
4. Zdarzenia scenariusza (komendy, awarie, okna, pogoda) i komendy głosowe na żywo.
5. Ruch i działania mieszkańców.
6. Fizyka: pogoda → rolety → ogrzewanie → temperatura → światło → energia i koszt.
7. Zapis prawdziwego stanu do logu.
8. Publikacja zegara, czujników (z zakłóceniami), komend i stanu dla wizualizatora.
9. Czekanie `tick_real_seconds / tempo` (w trybie offline i z własnym transportem bez czekania).

Na starcie każdy mieszkaniec stoi od razu tam, gdzie wskazuje jego plan dnia, bez przechodzenia przez drzwi.

### Mieszkańcy

Każda osoba ma plan dnia złożony z bloków (sen, poranek, poza domem, wieczór) z rozkładem
prawdopodobieństwa pokoi. Granice bloków przesuwają się codziennie losowo (ok. ±10 min).
Ruch między pokojami to łańcuch Markowa. Każde przejście prowadzi przez korytarz, więc czujnik ruchu
w korytarzu widzi przechodzącą osobę. Zamknięte drzwi otwierają się na jedną minutę, a w 10% przypadków
zostają otwarte. Osoba może siedzieć bez ruchu, czego czujnik ruchu nie wykrywa. Mieszkańcy działają też sami:

- zmieniają nastawę termostatu, gdy przez 30 min jest im za zimno lub za ciepło (dyskomfort liczy się
  w każdym pokoju, nastawę zmieniają tam, gdzie jest termostat),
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
i położenia rolet. Do tego dochodzi lampa: jasność × maksymalne natężenie. Rolety przesuwają się o 50% na minutę.

### Energia i koszt

Zużycie liczone osobno dla każdego grzejnika, lampy i głośnika oraz stałego obciążenia bazowego (50 W).
Koszt = kWh × cena bieżącej strefy taryfy G12.

### Akcje agentów

Akcje odebrane między krokami są stosowane na początku następnego kroku, w kolejności odbioru.
Każda jest sprawdzana w tej kolejności, a pierwszy błąd daje powód odrzucenia `<kod>:<czego dotyczy>`:

| Sprawdzenie | `reason` |
|---|---|
| 1. poprawny JSON i obiekt | `invalid_json` |
| 2. rodzaj aktuatora, pokój, urządzenie w pokoju (np. brak rolet w łazience) | `unknown_actuator:<rodzaj>`, `unknown_room:<pokój>`, `no_such_device:<actuator_id>` |
| 3. wymagane pola; brak, `null` i pusty tekst to to samo | `missing_field:agent_id`, `missing_field:reason`, `missing_field:value`, `missing_field:tick` |
| 4. typ wartości, kolor `#RRGGBB`, znana scena audio, całkowity `tick` | `invalid_value:<pole>`, `invalid_value:value`, `invalid_value:tick` |
| 5. zakres (jasność, rolety, głośność 0–100, nastawa 16–26) | `out_of_range:<pole>` |
| 6. wiek rozkazu | `invalid_value:tick` (krok z przyszłości), `stale_command:tick` (starszy niż `max_action_age_ticks`) |

`<pole>` to `setpoint` (termostat), `position` (rolety), `on`, `brightness`, `color` (światło), `on`, `volume`,
`scene` (audio) albo nazwa nieznanego pola. `invalid_value:value` znaczy, że światło lub audio dostało coś innego
niż obiekt albo pusty obiekt.

Wiek jest sprawdzany na końcu, bo stary rozkaz z wartością poza zakresem po odświeżeniu dalej byłby zły.
Dopiero po tych sprawdzeniach liczy się stan urządzenia, a zablokowane urządzenie nie jest powodem odrzucenia.

Odrzucona akcja nic nie zmienia i trafia do logu z `accepted: false`. Na każdą akcję, przyjętą
czy odrzuconą, symulator od razu odpowiada na `or/actuators/<actuator_id>/ack`:

```json
{"tick": 42, "sim_time": "2027-01-11T17:42:00", "agent_id": "agent_salon",
 "request_tick": 41, "accepted": false, "reason": "out_of_range:setpoint"}
```

Odpowiedź nie mówi, czy urządzenie zadziałało. Zablokowany aktuator dostaje `accepted: true`,
a agent może to wykryć tylko z czujników potwierdzeń, tak jak w prawdziwym domu.

Dla światła i audio można wysłać część pól, np. samo `{"brightness": 20}`. Światło i audio działają
od razu, rolety jadą 50% na minutę, termostat zmienia nastawę. Aktuator z awarią `actuator_stuck` przyjmuje rozkaz bez skutku (`effective: false`).
Opóźnienie akcji to `latency_ticks = krok zastosowania − tick z wiadomości agenta`.

### Komendy głosowe

Komendy ze scenariusza symulator publikuje na `or/user/command` z `source: "script"`. Oczekiwany efekt
(`expected`) trafia tylko do logu. Wizualizator może wysłać komendę na żywo z `source: "live"`.
Symulator zapisuje ją w logu, a błędną (brak tekstu, nieznany pokój, złe `source`) zapisuje
z `accepted: false` i powodem. Własne komendy symulatora wracające z brokera są pomijane.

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
| publikacja przy zmianie | drzwi, okna (przy zmianie i co 10 min) | `contact_heartbeat_ticks` |
| błędy rozpoznawania mowy | komendy głosowe | `noise.command_word_drop_prob` |

Czujniki potwierdzeń (rolety, nastawa, audio) i czujnik okna są tylko tam, gdzie jest to urządzenie,
np. nie ma `setpoint_korytarz` ani `blinds_lazienka`. Pole `tick` w wiadomości czujnika to krok pomiaru,
więc przy opóźnieniu agent widzi, ile minut ma odczyt.

Awarie mają trzy źródła:

- **scenariusz** (zdarzenie `fault`): awaria zawsze w tym samym miejscu i czasie, niezależnie od seeda.
  Tak testujemy odporność agentów, bo oba warianty MAS dostają identyczne warunki.
- **losowe** (`random_faults` w `config/sim.json`): domyślnie wyłączone. Po ustawieniu `prob_per_tick > 0`
  symulator w każdym kroku może zepsuć losowy czujnik albo aktuator na 30–120 kroków. Miejsce i czas zależą
  od seeda, więc dla danego seeda oba warianty MAS dostają te same awarie. Do osobnych eksperymentów
  z odpornością; w podstawowych scenariuszach zostają wyłączone, żeby nie zaciemniać wyników.
- **na żywo** (komenda `fault` na `or/sim/control`, sekcja 3): operator włącza awarię w trakcie przebiegu,
  np. na demo. W logu ma `source: "live"`.

Jedno urządzenie ma naraz najwyżej jedną awarię. Awaria ze scenariusza zawsze się zaczyna, bo scenariusz
ma być taki sam dla obu wariantów MAS. Jeśli urządzenie ma już inną awarię, tamta kończy się w tym kroku
(w logu `end`). Losowa awaria pomija takie urządzenie, a awaria na żywo jest odrzucana (`target_busy`).

Rodzaje awarii:

| Awaria | Efekt |
|---|---|
| `sensor_freeze` | czujnik powtarza ostatni odczyt opublikowany przed awarią |
| `sensor_offline` | czujnik nic nie publikuje (w logu `measured: null`) |
| `actuator_stuck` | rozkaz przyjęty, ale bez efektu |

---

## 8. Powtarzalność

Każda losowa część świata ma osobny generator liczb losowych, wyprowadzony z seeda:
pogoda, mieszkańcy, czujniki, awarie, komendy. W efekcie:

- ten sam seed i scenariusz → ten sam przebieg pogody, mieszkańców, szumu i awarii,
- akcje agentów nie zmieniają zachowania mieszkańców (każda osoba w każdym kroku losuje zawsze tyle samo liczb),
- zmiana poziomu szumu nie zmienia ruchu mieszkańców,
- klasyczny MAS i MAS z LLM są porównywane na identycznym świecie; różnice w stanie wynikają tylko z ich decyzji.

Czas odpowiedzi agentów przez sieć może się różnić między przebiegami, dlatego wyniki podajemy
jako średnią i rozrzut z kilku seedów. Awarie włączone na żywo też nie wynikają z seeda, więc przebieg
z nimi (i ze zmianą szumu na żywo) nie powtórzy się sam. Są jednak w logu, a do porównań używamy awarii ze scenariusza.

Sprawdzenie powtarzalności (bez agentów logi muszą być identyczne):

```bash
python simulator/sim.py --offline --seed 3 --run-id powt_a
python simulator/sim.py --offline --seed 3 --run-id powt_b
diff runs/powt_a/events.jsonl runs/powt_b/events.jsonl
```

`diff` pokazuje tylko pierwszą i ostatnią linię (`run_start` i `run_end`), bo różnią się nazwą przebiegu
`run_id`. Wszystkie zdarzenia pomiędzy są identyczne. Bez `--offline` (z brokerem) wynik jest taki sam,
jeśli nikt nie wysyła akcji ani komend.

---

## 9. Log przebiegu

`runs/<run_id>/events.jsonl` – jeden obiekt JSON na linię:

| `type` | Zawartość |
|---|---|
| `run_start` | seed, scenariusz, pełna konfiguracja |
| `state` | prawdziwy stan świata w danym kroku |
| `sensor` | `sensor`, `true`, `measured` (null gdy nie opublikowano), `dropped`, `delayed_from_tick` (krok pomiaru, także bez opóźnienia), `fault` |
| `agent_msg` | rozmowa agentów: `topic_agent` (odbiorca z tematu albo `all`), `msg` (cała wiadomość, przy złym JSON `{"_raw": ...}`) |
| `agent_status` | `agent_id`, `status` (`online`/`offline`); tylko zmiany, bez powtórek tego samego stanu |
| `action` | `actuator`, `payload`, `agent_id`, `accepted`, `reason`, `latency_ticks`, `effective` |
| `resident_action` | `resident`, `target`, `value`, `cause` (`thermostat_override`, `window`, `light_on`, `light_off`) |
| `user_command` | `room`, `text` (po szumie), `text_original`, `source`, `speaker`, `expected`, `accepted`, `reason` |
| `fault` | `fault`, `target`, `phase` (`start`/`end`), `source` (`scenario`/`random`/`live`) |
| `scenario_event` | pozostałe zdarzenia scenariusza (aktywności, okna, pogoda), cała treść w `event` |
| `sim_control` | `cmd`, `factor`, `accepted`, `reason`; dla `fault` także `fault`, `target`, `duration_ticks`, dla `noise` także `params` |
| `run_end` | łączna energia [kWh] i koszt [PLN] |

Przy opóźnieniu `delay_ticks = k` odczyty z ostatnich k kroków nie zostają opublikowane ani zapisane,
bo przebieg kończy się wcześniej. Prawdziwy stan (`state`) jest w logu z każdego kroku.

`tick` przy `agent_msg` i `agent_status` to krok zapisu. Wiadomość wysłana w kroku `t` (jej własny `tick` jest
w `msg`) trafia do logu w kroku `t+1`, przed rozkazami z tej samej paczki. Wiadomości z ostatniego kroku
są zapisane z jego numerem, tuż przed `run_end`. Rozkazów z ostatniego kroku nikt już nie wykona,
więc nie ma ich w logu.

Metryki liczone są z tego logu w `eval/`. Wizualizator może też odtwarzać z niego zapisane przebiegi
(format zdarzenia `state` jest taki sam jak wiadomości na `sim/truth/state`).

---

## 10. Struktura kodu i testy

```
simulator/
  sim.py            pętla główna, CLI, MQTT albo własny transport, tryb offline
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

Logika świata nie zależy od MQTT, więc da się ją testować bez brokera
(pytest jest w `requirements.txt`).

```bash
python -m pytest tests/
```

Testy sprawdzają m.in. determinizm (ten sam seed → identyczny log), niezależność mieszkańców
od poziomu szumu, sensowność fizyki, wszystkie przypadki odrzucenia akcji, gubienie i opóźnianie
odczytów, zmianę szumu na żywo, zapis rozmów agentów, własny transport oraz poprawność planów dnia.

---

## 11. Ograniczenia modelu

- Model cieplny jest uproszczony (jeden węzeł na pokój, brak masy termicznej ścian osobno od powietrza);
  daje sensowne rzędy wielkości, a jego celem jest porównanie wariantów MAS, nie projektowanie budynku.
- Wilgotność i CO₂ nie są modelowane.
- Kolor światła i scena audio nie wpływają na fizykę – są tylko zapisywane i pokazywane.
- Ceny prądu to syntetyczna taryfa dwustrefowa, nie rzeczywiste stawki.
- Mieszkańcy są syntetyczni; ich zachowanie wynika z planów i prawdopodobieństw w `house.json`.
