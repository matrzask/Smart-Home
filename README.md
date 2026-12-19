# Smart Home z inteligencją kontekstową

Projekt z przedmiotu Obliczenia rozpowszechnione (AGH, 2026/27). System wieloagentowy sterujący
inteligentnym domem w dwóch wariantach: klasyczny MAS (reguły) i MAS z LLM, porównywane
w tym samym symulatorze środowiska.

## Zespół

| Osoba            | Rola          |
| ---------------- | ------------- |
| Jakub Sikora     | symulator     |
| Maciej Trzaskacz | wizualizator  |
| Patryk Skowron   | MAS klasyczny |
| Serhii Zeliuk    | MAS z LLM     |
| Adam Tokarz      | ewaluacja     |

## Dokumenty

- `contracts/api.md` – kontrakt API (tematy MQTT, czujniki, aktuatory)
- `CHANGELOG.md` – zmiany w kontrakcie od tagu `faza-1`
- `simulator/README.md` – dokumentacja symulatora
- `docs/OR-faza1.pptx` – prezentacja fazy 1
- `docs/llm.md` - opis działania LLM w fazie 4
- `docs/mas.md` – wariant A (klasyczny MAS): agenci, protokół, koordynacja, odstępstwa od fazy 1

---

## Struktura

```
docker-compose.yml     broker MQTT (Mosquitto)
simulator/             symulator: dom, mieszkańcy, czujniki, zakłócenia, log JSONL
visualizer/            wizualizator Next.js: podgląd stanu domu przez MQTT
config/                parametry przebiegu (sim.json) oraz dom i mieszkańcy (house.json)
scenarios/             scenariusze testowe
tests/                 testy symulatora, agentów i ewaluacji (pytest)
agents/mas/            wariant A: klasyczny MAS (12 agentów), opis w docs/mas.md
agents/run_mas.py      uruchamia wszystkich agentów MAS, każdego jako osobny proces
agents/rule_agent.py   prosty agent z fazy 2 (punkt odniesienia)
config/agents.json     parametry agentów, polityka (policy: rules) i kadencja decyzji
config/scenes.json     sceny (film, noc, poranek, wyjście), config/commands.json: słownik komend
contracts/api.md       kontrakt API: tematy MQTT i formaty JSON
CHANGELOG.md           zmiany w kontrakcie
eval/summarize.py      ewaluacja: metryki z prawdziwego stanu (events.jsonl), średnia i odchylenie
eval/run_faza3.py      cała ewaluacja fazy 3 jedną komendą
eval/results/          zapisane wyniki i spakowane logi przebiegów (np. eval/results/faza2/)
runs/                  wyniki przebiegów (nie commitujemy)
```

## Uruchomienie od zera

Wymagania: Python 3.10+, Docker (albo dowolny broker MQTT na localhost:1883), Node.js 20.9+ (tylko do
wizualizatora).

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d                                  # broker MQTT
```

### Sam symulator

```bash
python simulator/sim.py --seed 1 --run-id seed1
```

Domyślny scenariusz to wieczór filmowy (17:00–23:00, 360 kroków). Jeden krok to minuta w symulacji
i 2 s na zegarku, więc cały przebieg trwa ok. 12 minut. Szybciej: `--tick-real-seconds 0.5`.
Inny scenariusz: `--scenario scenarios/awaria_czujnika.json`. Log zapisuje się w `runs/seed1/events.jsonl`.

Bez brokera i bez czekania (np. żeby sprawdzić, czy wszystko działa):

```bash
python simulator/sim.py --offline --seed 1 --run-id test
python -m pytest tests/
```

Wszystkie opcje są opisane w [`simulator/README.md`](simulator/README.md).

### Wizualizator

Przy działającym brokerze i symulatorze (bez `--offline`) uruchom w osobnym terminalu:

```bash
cd visualizer
npm install
npm run dev
```

Podgląd jest dostępny pod adresem http://localhost:3000. Pokazuje stan pomieszczeń,
obecność domowników, pogodę, energię, koszt i awarie. Wybór pokoju, warstwy planu
oraz filtrowanie dziennika działają lokalnie. Pauza, wznowienie, tempo i wysyłanie poleceń
działają przez MQTT.
Potwierdzenie wysłania oznacza odbiór przez broker, nie wykonanie przez symulator lub agentów.
Dziennik ma trzy zakładki: „Zdarzenia” (zmiany prawdziwego stanu z `sim/truth/state`), „Decyzje agentów”
(rozkazy z uzasadnieniem i wynikiem walidacji: przyjęty albo odrzucony z powodem) i „Rozmowy agentów”
(wiadomości zwinięte po `conversation_id`, z konfliktem przy odrzuconej propozycji). Pasek „Agenci” pokazuje
12 agentów i to, kto działa. Panel „Symuluj awarię” włącza awarie urządzeń oraz trudne albo normalne warunki
(szum czujników).

Połączenie z MQTT obsługuje serwer Next.js; domyślny broker to `mqtt://127.0.0.1:1883`.
Konfiguracja i szczegóły: [visualizer/README.md](visualizer/README.md).

### Seed i zakłócenia

Seed ustawia się flagą `--seed` albo kluczem `seed` w `config/sim.json`. Ten sam seed i ta sama
konfiguracja dają ten sam log prawdziwego stanu. Jak to sprawdzić, opisuje sekcja 8 w `simulator/README.md`.

Zakłócenia zmienia się w `config/sim.json`, bez zmiany kodu:

| Klucz                                           | Domyślnie  | Co robi                                          |
| ----------------------------------------------- | ---------- | ------------------------------------------------ |
| `noise.temp_sd_c`                               | 0.3        | szum czujnika temperatury [°C]                   |
| `noise.lux_rel_sd`                              | 0.05       | szum czujnika światła (względny)                 |
| `noise.dropout_prob`                            | 0.02       | szansa, że próbka zginie                         |
| `noise.delay_ticks`                             | 0          | o ile kroków spóźniają się odczyty               |
| `noise.pir_detect_prob`, `noise.pir_false_prob` | 0.95, 0.01 | czujnik ruchu: wykrycie osoby, fałszywy alarm    |
| `random_faults.prob_per_tick`                   | 0.0        | szansa na losową awarię w kroku (0 to wyłączone) |

Można również skopiować `config/sim.json` i uruchomić z `--config config/moj.json`.

Awarie czujników i urządzeń są w scenariuszach (np. `scenarios/awaria_czujnika.json`).
Awarię da się też włączyć w trakcie przebiegu:

```bash
docker compose exec broker mosquitto_pub -t or/sim/control \
  -m '{"cmd": "fault", "fault": "sensor_offline", "target": "motion_salon", "duration_ticks": 20}'
```

Rodzaje awarii to `sensor_freeze`, `sensor_offline` i `actuator_stuck`. Każda trafia do logu.

### Wariant A: klasyczny MAS (faza 3)

12 agentów, każdy jako osobny proces: 6 agentów pokoi, agent komend, koordynator i 4 agentów urządzeń
(światło, rolety, ogrzewanie, audio). Opis ról, protokołu i koordynacji: [`docs/mas.md`](docs/mas.md).

Od zera, w trzech terminalach (broker musi działać: `docker compose up -d`):

```bash
# terminal 1: agenci (kończą razem z symulatorem; z --keep-running czekają na kolejne przebiegi)
python agents/run_mas.py

# terminal 2: wizualizator, http://localhost:3000 (otwórz go przed startem symulatora)
cd visualizer && npm install && npm run dev

# terminal 3: symulator, jeden scenariusz (ok. 3 minuty przy 0,5 s na krok)
python simulator/sim.py --scenario scenarios/wieczor_filmowy.json --seed 1 --run-id mas_film_s1 --tick-real-seconds 0.5
```

W trakcie przebiegu (z czwartego terminala albo z panelu „Zakłócenia na żywo” w wizualizatorze):

```bash
# trudne warunki: szum ×2, 10% zgubionych odczytów, opóźnienie 3 kroki, gorszy czujnik ruchu
docker compose exec broker mosquitto_pub -t or/sim/control -m '{"cmd": "noise", "params": {"temp_sd_c": 0.6, "dropout_prob": 0.1, "delay_ticks": 3, "pir_detect_prob": 0.8, "pir_false_prob": 0.02}}'
# awaria: rolety w salonie przestają reagować na 60 kroków
docker compose exec broker mosquitto_pub -t or/sim/control -m '{"cmd": "fault", "fault": "actuator_stuck", "target": "blinds_salon", "duration_ticks": 60}'
# padnięcie jednego agenta i jego powrót
python agents/run_mas.py --stop coordinator
python agents/run_mas.py --start coordinator
python agents/run_mas.py --list
```

W PowerShellu cudzysłowy w `-m` zapisuje się tak: `-m '{\"cmd\": \"pause\"}'`.

**Co zmienić i gdzie:**

| Co                 | Jak                                                                                                        |
| ------------------ | ---------------------------------------------------------------------------------------------------------- |
| scenariusz         | `--scenario scenarios/<plik>.json` w `sim.py` albo `--scenarios` w `eval/run_faza3.py`                     |
| seed               | `--seed N` w `sim.py` albo `--seeds 1 2 3` w `eval/run_faza3.py`                                           |
| kadencja decyzji   | `decision_period_ticks` w `config/agents.json` (teraz 5 kroków); ta sama wartość obowiązuje w fazie 4      |
| polityka decyzyjna | `policy` w `config/agents.json` (`rules`; w fazie 4 dojdzie `llm`)                                         |
| progi reguł        | sekcja `mas` w `config/agents.json`, sceny w `config/scenes.json`, słownik komend w `config/commands.json` |
| tempo              | `--tick-real-seconds` w `sim.py` albo przycisk tempa w wizualizatorze                                      |

Prosty agent z fazy 2 (tylko ogrzewanie, 5 procesów) zostaje jako punkt odniesienia: `python agents/run_rule_agents.py`,
opis reguł w `agents/rule_agent.py`.

### Ewaluacja

**Metryki**

`eval/summarize.py` liczy metryki z fazy 1 (slajd 07) z logu `runs/<id>/events.jsonl`. Liczy je
z prawdziwego stanu świata, a nie z pomiarów, które widzą agenci. `eval/run_faza3.py` wywołuje go dla każdego
przebiegu i zbiera wyniki po seedach: średnia ± odchylenie standardowe (min–max), a Δ to różnica względem
wariantu `bez_agentow` liczona parami na tym samym seedzie.

Wszystkie metryki są wierszami tabel w [`eval/results/faza3/summary.md`](eval/results/faza3/summary.md),
w tej samej kolejności i z tymi samymi numerami (kolumna „nr”). Wiersz jest tam pomijany, gdy w scenariuszu nie ma
dla niego danych (np. 4, gdy scenariusz nie ma komend potocznych) albo gdy wszystkie warianty mają same zera
(tylko metryki 5, 18, 20, 21, 22 i 24), ale numery pozostałych się nie zmieniają. Te same wartości dla każdego
przebiegu osobno są w `runs.csv` i `summary.json`.

| Nr  | Grupa                   | Metryka                  | W `summary.md`                                     | Opis                                                                                                                                                                                                                                 |
| --- | ----------------------- | ------------------------ | -------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| 1   | Komendy                 | `command_accuracy_pct`   | trafność komend [%]                                | % komend z oczekiwanym efektem (`expected` w scenariuszu), po których prawdziwy stan aktuatorów zgadza się z oczekiwanym najpóźniej po `deadline_ticks` krokach (domyślnie 3), a przy `hold_ticks` utrzymuje się jeszcze tyle kroków |
| 2   |                         | `accuracy_prosta_pct`    | – komendy proste [%]                               | to samo co 1, tylko dla komend z `level: prosta`                                                                                                                                                                                     |
| 3   |                         | `accuracy_naturalna_pct` | – komendy naturalne [%]                            | to samo co 1, tylko dla komend z `level: naturalna`                                                                                                                                                                                  |
| 4   |                         | `accuracy_potoczna_pct`  | – komendy potoczne [%]                             | to samo co 1, tylko dla komend z `level: potoczna`                                                                                                                                                                                   |
| 5   |                         | `commands_already_ok`    | komendy spełnione już w chwili wypowiedzenia       | komendy, których oczekiwany stan panował już przed nimi: nie sprawdzają zrozumienia, więc im mniej, tym lepiej                                                                                                                       |
| 6   |                         | `reaction_ticks`         | czas reakcji [kroki]                               | kroki od komendy do pierwszej przyjętej akcji z poprawną wartością na aktuatorze z `expected` (szukamy w ciągu 10 kroków), średnia z komend, na które była taka akcja                                                                |
| 7   |                         | `reaction_s`             | czas reakcji [s]                                   | to samo co 6, w sekundach czasu rzeczywistego (`tick_real_seconds`)                                                                                                                                                                  |
| 8   | Energia i koszt         | `energy_kwh`             | energia [kWh]                                      | zużyta energia z `run_end`                                                                                                                                                                                                           |
| 9   |                         | `cost_pln`               | koszt energii [PLN]                                | koszt przebiegu z `run_end` (taryfa z `config/sim.json`)                                                                                                                                                                             |
| 10  |                         | `cost_pln_day`           | koszt energii na dobę [PLN]                        | koszt przeliczony na dobę                                                                                                                                                                                                            |
| 11  |                         | `cost_change_pct`        | zmiana kosztu [%]                                  | tylko w kolumnach Δ: (koszt − koszt `bez_agentow`) / koszt `bez_agentow` · 100, parami na tym samym seedzie; ujemna = oszczędność                                                                                                    |
| 12  | Komfort                 | `discomfort_min`         | dyskomfort [minuty-osoby]                          | minuty-osoby w pokojach z termostatem, w których temperatura odbiega od `pref_now_c` mieszkańca o więcej niż 1 °C                                                                                                                    |
| 13  |                         | `discomfort_pct`         | dyskomfort [% czasu w pokojach]                    | to samo co 12 jako % minut-osób spędzonych w pokojach z termostatem                                                                                                                                                                  |
| 14  | Akcje agentów           | `unwanted_actions`       | niepożądane akcje                                  | przyjęte akcje sprzeczne z prawdziwym stanem bez komendy w tym pokoju w ostatnich 5 krokach: zgaszenie światła przy kimś, kto nie śpi, albo nastawa w zajętym pokoju niższa niż preferencja obecnych − 1 °C                          |
| 15  |                         | `actions`                | akcje agentów                                      | liczba akcji wysłanych przez agentów                                                                                                                                                                                                 |
| 16  |                         | `rejected`               | odrzucone akcje                                    | liczba akcji odrzuconych przez symulator (`accepted: false`; powody w `rejected_by_reason` w `runs.csv`)                                                                                                                             |
| 17  |                         | `rejected_pct`           | odrzucone akcje [%]                                | to samo co 16 jako % wszystkich akcji                                                                                                                                                                                                |
| 18  |                         | `ineffective_actions`    | akcje bez skutku (zablokowane urządzenie)          | akcje przyjęte bez skutku (aktuator z awarią `actuator_stuck`)                                                                                                                                                                       |
| 19  |                         | `latency_ticks_mean`     | opóźnienie akcji [kroki]                           | średnie opóźnienie akcji (krok zastosowania − krok z wiadomości agenta)                                                                                                                                                              |
| 20  | Zakłócenia i współpraca | `faults`                 | awarie                                             | liczba awarii w przebiegu: ze scenariusza, losowych i włączonych na żywo (podział w `faults_by_source` w `runs.csv`)                                                                                                                 |
| 21  |                         | `agent_messages`         | wiadomości agent-agent                             | liczba wiadomości między agentami (`agent_msg`)                                                                                                                                                                                      |
| 22  |                         | `conflicts`              | konflikty priorytetów                              | decyzje koordynatora, w których propozycja zderzyła się z innym ustaleniem (niepuste pole `conflict`)                                                                                                                                |
| 23  |                         | `conflicts_ok_pct`       | konflikty rozstrzygnięte zgodnie z priorytetem [%] | % konfliktów rozstrzygniętych zgodnie z kolejnością bezpieczeństwo > komenda > komfort > energia; remisów nie oceniamy                                                                                                               |
| 24  |                         | `agent_failures`         | padnięcia agentów                                  | ile razy agent przestał działać (`agent_status`: online → offline)                                                                                                                                                                   |

Koszt LLM dojdzie w fazie 4, kiedy w logu będą wywołania LLM.

**Faza 2 (Ewaluacja prostego agenta), jedną komendą:**

Komenda liczy metryki z 3 przebiegów z agentem regułowym (scenariusz „wieczór filmowy”, seedy 1, 2 i 3)
z logów zapisanych w repozytorium:

```bash
python eval/summarize.py "eval/results/faza2/agent/runs/*"
```

Wynik, który zwraca:

```
run_id                                seed  command_accuracy_pct        reaction_ticks              cost_pln        discomfort_min      unwanted_actions               actions          rejected_pct                faults
agent_s1                                 1                  0.00                     –                 23.69                   510                     2                    23                  0.00                     1
agent_s2                                 2                  0.00                     –                 24.62                   560                     3                    23                  0.00                     1
agent_s3                                 3                  0.00                     –                 25.91                   530                     2                    26                  0.00                     1

n = 3 przebiegów
  command_accuracy_pct: średnia 0.00, odch. std. 0.00
            energy_kwh: średnia 24.40, odch. std. 0.93
              cost_pln: średnia 24.74, odch. std. 1.12
          cost_pln_day: średnia 98.97, odch. std. 4.47
        discomfort_min: średnia 533.33, odch. std. 25.17
        discomfort_pct: średnia 50.74, odch. std. 2.32
      unwanted_actions: średnia 2.33, odch. std. 0.58
               actions: średnia 24, odch. std. 1.73
              rejected: średnia 0, odch. std. 0.00
          rejected_pct: średnia 0.00, odch. std. 0.00
   ineffective_actions: średnia 0, odch. std. 0.00
    latency_ticks_mean: średnia 1, odch. std. 0.00
                faults: średnia 1, odch. std. 0.00
```

Ten sam wynik w tabelach:

| run_id   | seed | command_accuracy_pct | reaction_ticks | cost_pln | discomfort_min | unwanted_actions | actions | rejected_pct | faults |
| -------- | ---- | -------------------- | -------------- | -------- | -------------- | ---------------- | ------- | ------------ | ------ |
| agent_s1 | 1    | 0.00                 | –              | 23.69    | 510            | 2                | 23      | 0.00         | 1      |
| agent_s2 | 2    | 0.00                 | –              | 24.62    | 560            | 3                | 23      | 0.00         | 1      |
| agent_s3 | 3    | 0.00                 | –              | 25.91    | 530            | 2                | 26      | 0.00         | 1      |

| Metryka (n = 3 przebiegów) | Średnia | Odch. std. |
| -------------------------- | ------- | ---------- |
| command_accuracy_pct       | 0.00    | 0.00       |
| energy_kwh                 | 24.40   | 0.93       |
| cost_pln                   | 24.74   | 1.12       |
| cost_pln_day               | 98.97   | 4.47       |
| discomfort_min             | 533.33  | 25.17      |
| discomfort_pct             | 50.74   | 2.32       |
| unwanted_actions           | 2.33    | 0.58       |
| actions                    | 24      | 1.73       |
| rejected                   | 0       | 0.00       |
| rejected_pct               | 0.00    | 0.00       |
| ineffective_actions        | 0       | 0.00       |
| latency_ticks_mean         | 1       | 0.00       |
| faults                     | 1       | 0.00       |

**Faza 3 (Ewaluacja wariantu A), jedną komendą:**

```bash
python eval/run_faza3.py
```

Uruchamia 6 scenariuszy × seedy 1–5 × 3 warianty (90 przebiegów) na identycznych światach: `bez_agentow`
(sam dom, punkt odniesienia), `agent_f2` (agent regułowy z fazy 2, tylko ogrzewanie) i `mas` (wariant A).
Agenci działają tu na szynie w pamięci zamiast brokera: ten sam kod i te same wiadomości, ale bez czekania,
więc 90 przebiegów trwa ok. minuty i zawsze daje ten sam wynik. `--transport mqtt` uruchamia zamiast tego
prawdziwe procesy przez broker. Sprawdziliśmy to na 10 przebiegach wariantu `mas` (`wieczor_filmowy`
i `s3_konflikt_priorytetow`, seedy 1–5, Mosquitto, 0,15 s na krok): wszystkie metryki wyszły identyczne jak na
szynie w pamięci. Wyniki, konfiguracja i lista seedów: [`eval/results/faza3/`](eval/results/faza3/summary.md).
Seria z koordynatorem zabitym w 120. kroku:
`python eval/run_faza3.py --variants mas --kill coordinator@120 --out eval/results/faza3/padniecie_koordynatora`.

Scenariusze z fazy 1 (slajd 07): `s1_dzien_roboczy` (pełna doba, G12), `s2_komendy_potoczne` (30 komend:
po 10 prostych, naturalnych i potocznych), `s3_konflikt_priorytetow`, `s4_zaklocenia` (S1 z szumem ×2, 10%
zgubionych odczytów, opóźnieniem 3 kroki, gorszym czujnikiem ruchu, zablokowanymi roletami i termostatem,
zamrożonym i milczącym czujnikiem); do tego `wieczor_filmowy` i `awaria_czujnika` z fazy 2. Parametry agentów
sprawdzaliśmy i stroiliśmy na seedach 101–103 i 201–212, a wyniki liczymy na seedach 1–5.

Wybrane wyniki: dla każdego scenariusza z fazy 1 metryki, które on sprawdza (średnia ± odchylenie standardowe,
seedy 1–5. Sama liczba oznacza ten sam wynik we wszystkich seedach):

| Scenariusz              | Metryka                            | Bez agentów | Agent z fazy 2 | MAS                                          |
| ----------------------- | ---------------------------------- | ----------- | -------------- | -------------------------------------------- |
| S1 dzień roboczy        | koszt [PLN/dobę]                   | 110,4 ± 1,3 | 98,7 ± 0,7     | 98,4 ± 0,7                                   |
| S1 dzień roboczy        | zmiana kosztu [%]                  | –           | −10,6 ± 0,9    | −10,9 ± 0,7                                  |
| S1 dzień roboczy        | dyskomfort [min-osoby]             | 1354 ± 217  | 1865 ± 91      | 570 ± 50                                     |
| S1 dzień roboczy        | niepożądane akcje                  | 0           | 10,0 ± 2,0     | 2,0 ± 1,9                                    |
| S2 komendy potoczne     | trafność komend [%]                | 0           | 0              | 63,3 (proste 100, naturalne 80, potoczne 10) |
| S3 konflikt priorytetów | trafność komend [%]                | 16,7        | 16,7           | 100                                          |
| S3 konflikt priorytetów | konflikty zgodne z priorytetem [%] | –           | –              | 100 (27,8 ± 1,1 konfliktu na przebieg)       |
| S4 zakłócenia           | dyskomfort [min-osoby]             | 1354 ± 217  | 1876 ± 242     | 603 ± 74                                     |
| S4 zakłócenia           | niepożądane akcje                  | 0           | 12,6 ± 0,5     | 3,6 ± 1,7                                    |
| S4 zakłócenia           | akcje bez skutku                   | 0           | 2,6 ± 2,5      | 10,0 ± 1,2                                   |

Bez agentów nikt nie wykonuje komend. 16,7% w S3 to 1 z 6 komend, której oczekiwany stan panował już przed jej
wypowiedzeniem. Bez agentów S1 i S4 dają ten sam wynik, bo zakłócenia dotyczą czujników i aktuatorów, z których
korzystają tylko agenci. Konflikty MAS rozstrzyga zgodnie z priorytetem w 100% także w pozostałych scenariuszach.

Gdzie wariant A radzi sobie źle (kandydaci na hipotezy fazy 4) opisuje koniec [`docs/mas.md`](docs/mas.md).

## Źródła

Rozwiązania porównane w fazie 1 (`docs/OR-faza1.pptx`, slajd 02 „Istniejące rozwiązania”):

- D. Rivkin, F. Hogan, A. Feriani, A. Konar, A. Sigal, X. Liu, G. Dudek, _SAGE: Smart home Agent with
  Grounded Execution_, arXiv:2311.00772, 2023. https://arxiv.org/abs/2311.00772
- Home Assistant: platforma automatyki domowej z regułami „if-this-then-that”. https://www.home-assistant.io/
- Google Home: https://home.google.com/ , Amazon Alexa: https://developer.amazon.com/alexa

## Zasady, których się trzymamy przez cały projekt

1. **Rozproszenie:** każdy agent to osobny proces; komunikacja tylko przez broker.
2. **Kontrakt:** oba warianty MAS (klasyczny i z LLM) używają tego samego `contracts/api.md`
   – tych samych czujników i tych samych akcji.
3. **Powtarzalność:** seed ustala losową część świata (obecność osób, szum, gubienie próbek).
   Czas reakcji agentów przez sieć może się różnić między przebiegami – dlatego wyniki
   podajemy jako średnią i rozrzut z co najmniej 5 przebiegów.
4. **Logi:** wszystko, co będzie potrzebne do ewaluacji, trafia do `runs/<run_id>/events.jsonl`.
   W wariancie z LLM logujcie dodatkowo prompt, odpowiedź, liczbę tokenów i czas odpowiedzi.
5. **Sekrety:** klucze API tylko w `.env` (wzór w `.env.example`), nigdy w repozytorium.
6. **Dane:** wyłącznie syntetyczne, bez prawdziwych danych osobowych.
7. **Wersje:** po każdej fazie tag w repozytorium: `faza-1`, `faza-2`, ... `faza-5`.

## Wkład indywidualny w fazie 3

| Osoba            | Za co odpowiadała                                                                                                                                                                                                                                                                                | Najważniejsze pliki i pull requesty                                                                                                                                                                                                                                                                                          |
| ---------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Patryk Skowron   | wariant A: architektura, agenci MAS, protokół i koordynacja, walidator, punkt wymiany na fazę 4; poprawki symulatora po fazie 2, scenariusze S1–S4, ewaluacja fazy 3; w wizualizatorze Macieja dołożone rozmowy agentów, pasek „kto działa” i przyciski szumu (na gałęzi `faza-3-mas-klasyczny`) | `agents/mas/`, `agents/run_mas.py`, `config/agents.json`, `config/scenes.json`, `config/commands.json`, `docs/mas.md`, `contracts/api.md`, `CHANGELOG.md`, `simulator/`, `scenarios/s1–s4`, `eval/run_faza3.py`, `visualizer/lib/agent-messages.ts`, `visualizer/app/components/agent-conversations.tsx`, `agents-strip.tsx` |
| Jakub Sikora     | do uzupełnienia                                                                                                                                                                                                                                                                                  |                                                                                                                                                                                                                                                                                                                              |
| Adam Tokarz      | ewaluacja fazy 3: opis metryk i wyników w README, tabele w `summary.md`, przeliczenie i sprawdzenie wyników | `README.md`, `eval/run_faza3.py`, `eval/results/faza3/` |
| Maciej Trzaskacz | wizualizator: wywoływanie awarii z panelu, przełączanie między stanem symulacji a odczytami czujników oraz dziennik decyzji agentów z uzasadnieniami i wynikiem walidacji | `visualizer/`: `app/page.tsx`, `app/components/agent-decisions.tsx`, `app/components/sensor-display.tsx`, `lib/agent-decisions.ts`, `lib/sensor-readings.ts` (commity `014867e`, `905df37`, `9a30ae7`) |
| Serhii Zeliuk    | do uzupełnienia                                                                                                                                                                                                                                                                                  |                                                                                                                                                                                                                                                                                                                              |

Wkład w fazie 2 (Maciej Trzaskacz): wizualizator Next.js z podglądem stanu domu przez MQTT, sterowanie symulacją
(pauza, wznowienie, tempo) i wysyłanie poleceń do agentów.

## Deklaracja użycia narzędzi AI

Każda osoba opisuje, jakich narzędzi AI użyła w swojej części i do czego, oraz umie wyjaśnić jej kod.

- **Symulator (Jakub Sikora):**
  - **Faza 1 (Claude Opus 5.5 w trybie medium, claude.ai):** pomoc przy przygotowaniu specyfikacji
    symulatora i części prezentacji.
  - **Faza 2 (Claude Opus 5.5, Claude Code):** pomoc przy pisaniu kodu symulatora i testów według tej
    specyfikacji, przy sprawdzaniu zgodności z `contracts/api.md` i przy redagowaniu `simulator/README.md`.
    Kod napisany w Claude Code dodatkowo sprawdzał Claude Opus 5.5 w trybie medium.
    Decyzje o modelu, parametrach i niejasnościach specyfikacji podejmował autor.
    Kod został przejrzany i przetestowany.
- **Ewaluacja (Adam Tokarz):**
  - **Faza 2 (Claude Opus 5.5, Claude Code):** pomoc przy napisaniu `eval/summarize.py` według metryk
    ze slajdu 07, testów `tests/test_eval.py`, sekcji „Ewaluacja” w README oraz przy uruchomieniu i opisie
    przebiegów porównawczych (bez agentów, agent regułowy). Definicje metryk (tolerancja
    komfortu, termin komendy, co jest niepożądaną akcją) ustalił autor. Kod został przejrzany i przetestowany.
  - **Faza 3 (Claude Opus 5.5, Claude Code):** pomoc przy opisie metryk i wyników w README, tabelach
    w `summary.md` oraz przeliczeniu i sprawdzeniu wyników. Zakres i formę zmian ustalił autor. Zmiany zostały przejrzane.
- **MAS klasyczny (Patryk Skowron):**
  - **Faza 2 (Claude Code):** pomoc przy napisaniu agenta regułowego (`agents/rule_agent.py`,
    `agents/run_rule_agents.py`, `config/agents.json`), testów `tests/test_rule_agent.py` i opisu agenta
    w sekcji „Agenci i ewaluacja” oraz przy porównaniu kilku zestawów progów reguł w przebiegach
    z seedami 1–3. Wybór reguł i progów zatwierdził autor.
  - **Faza 3 (Claude Opus 5.5, Claude Code):** pomoc przy pisaniu specyfikacji i kodu wariantu A (`agents/mas/`, `agents/run_mas.py`),
    testów, poprawek symulatora, scenariuszy S1–S4, skryptów ewaluacji, dodatków w wizualizatorze i `docs/mas.md`. Słownik komend powstał bez wglądu
    w komendy testowe scenariusza S2. Zakres prac i połączenie z częściami zespołu ustalił autor.
    Kod został przejrzany przez autora i przetestowany, także na brokerze Mosquitto z 12 procesami.
- **Wizualizator (Maciej Trzaskacz):**
  - **Codex (GPT 6.1 Sol):** pomoc przy podłączeniu MQTT do serwera Next.js, implementacji interfejsu
    opartego na stanie symulatora oraz sprawdzeniu kompilacji, logiki zdarzeń i widoków responsywnych.
- **MAS + LLM (Serhii Zeliuk):**
  - **Codex (GPT 6.2 Astra):** przeanalizowanie systemu i ustalenie reguł integracji LLM z resztą systemu.
