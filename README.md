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

---

## Struktura

```
docker-compose.yml     broker MQTT (Mosquitto)
simulator/             symulator: dom, mieszkańcy, czujniki, zakłócenia, log JSONL
visualizer/            wizualizator Next.js: podgląd stanu domu przez MQTT
config/                parametry przebiegu (sim.json) oraz dom i mieszkańcy (house.json)
scenarios/             scenariusze testowe
tests/                 testy symulatora i agenta regułowego (pytest)
agents/                agent regułowy (wariant klasyczny); parametry i kadencja w config/agents.json
contracts/api.md       kontrakt API: tematy MQTT i formaty JSON
CHANGELOG.md           zmiany w kontrakcie
eval/summarize.py      ewaluacja: metryki z prawdziwego stanu (events.jsonl), średnia i odchylenie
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
Dziennik przedstawia zaobserwowane zmiany stanu, nie decyzje agentów.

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

### Agenci i ewaluacja

Wariant klasyczny MAS to agent regułowy `agents/rule_agent.py`. Jeden proces to jeden agent, który steruje
termostatem jednego pokoju: salonu, kuchni, sypialni, pokoju dziecka albo łazienki (w korytarzu nie ma
termostatu). Agent zna świat tylko z MQTT. Czyta `temp_<pokój>`, `motion_<pokój>` i `setpoint_<pokój>`,
wysyła nastawę na `or/actuators/thermostat_<pokój>/set` i sprawdza odpowiedź na `.../ack`.
Pole `reason` w każdej akcji podaje regułę i odczyty, które o niej zdecydowały.

| Reguła         | Warunek                                       | Akcja                            |
| -------------- | --------------------------------------------- | -------------------------------- |
| R1 komfort     | ruch w ostatnich 30 min i temperatura < 21 °C | nastawa 22 °C, jeśli jest niższa |
| R2 oszczędność | brak ruchu od 30 min                          | nastawa 18 °C, jeśli jest wyższa |

Progi są w `config/agents.json` (sekcja `rule_agent`). Komfort to 22 °C, bo termostat trzyma pokój
ok. 0,2–0,3 °C poniżej nastawy, a wieczorne preferencje mieszkańców to 22–23 °C. Agent nie uznaje pokoju
za pusty, gdy czujnik ruchu milczy (np. awaria `sensor_offline`), i nie podnosi nastawy bez świeżego
odczytu temperatury (najwyżej sprzed 5 kroków). Jeśli po dwóch okresach nastawa się nie zmieniła
(np. `actuator_stuck`), powtarza rozkaz.

**Kadencja decyzji** jest wspólna dla obu wariantów MAS: `decision_period_ticks` w `config/agents.json`,
obecnie 5 kroków (5 min symulacji, 10 s przy domyślnym tempie). Agent decyduje w krokach z `or/clock`
podzielnych przez 5. Zegar kroku t przychodzi przed czujnikami z tego kroku, więc decyzja opiera się na
odczytach do kroku t−1, a symulator stosuje rozkaz na początku kroku t+1 (`latency_ticks` = 1).

Znane ograniczenia (do poprawy w fazie 3): czujnik ruchu nie widzi osób śpiących ani siedzących bez ruchu
(film), więc po 30 min ciszy agent potrafi obniżyć nastawę w zajętym pokoju. Fałszywy alarm czujnika ruchu
może włączyć grzanie w pustym pokoju. Agent nie wykrywa zamrożonego czujnika temperatury, nie ma nastawy
nocnej i nie obsługuje komend głosowych.

Agentów uruchamiamy przed symulatorem, bo symulator na nich nie czeka. Przy porównaniu z wariantem
z LLM oba warianty muszą działać w tym samym tempie (`--tick-real-seconds`).

```bash
# terminal 1: agenci we wszystkich pokojach z termostatem (5 procesów)
python agents/run_rule_agents.py                  # kończą pracę razem z symulatorem
python agents/run_rule_agents.py --keep-running   # albo czekają na kolejne przebiegi (Ctrl+C kończy)
# pojedynczy agent: python agents/rule_agent.py --room salon

# terminal 2: symulator
python simulator/sim.py --seed 1 --run-id agent_s1
# seria seedów, gdy agenci działają z --keep-running (ok. 3 min na przebieg)
for s in 1 2 3; do python simulator/sim.py --seed $s --run-id agent_s$s --tick-real-seconds 0.5; done
# PowerShell: foreach ($s in 1..3) { python simulator/sim.py --seed $s --run-id agent_s$s --tick-real-seconds 0.5 }
```

Powtórzcie dla kilku seedów (np. 1–5).

### Ewaluacja

`eval/summarize.py` liczy metryki z fazy 1 (slajd 07) z logu `runs/<id>/events.jsonl`. Liczy je
z prawdziwego stanu świata, a nie z pomiarów, które widzą agenci.

| Metryka                                          | Jak liczona                                                                                                                                                                           |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `command_accuracy_pct`                           | % komend z oczekiwanym efektem (`expected` w scenariuszu), po których prawdziwy stan aktuatorów zgadza się z oczekiwanym najpóźniej po `deadline_ticks` krokach (domyślnie 3)         |
| `reaction_ticks`, `reaction_s`                   | kroki (i sekundy) od komendy do pierwszej przyjętej akcji z poprawną wartością                                                                                                        |
| `cost_pln`, `energy_kwh`, `cost_pln_day`         | koszt i energia z `run_end`, koszt przeliczony na dobę                                                                                                                                |
| `discomfort_min`, `discomfort_pct`               | minuty-osoby w pokojach z termostatem, w których temperatura odbiega od `pref_now_c` mieszkańca o więcej niż 1 °C                                                                     |
| `unwanted_actions`                               | przyjęte akcje sprzeczne z prawdziwym stanem bez komendy w tym pokoju: zgaszenie światła przy kimś, kto nie śpi, albo nastawa w zajętym pokoju niższa niż preferencja obecnych − 1 °C |
| `actions`, `rejected_pct`, `ineffective_actions` | liczba akcji, odsetek odrzuconych przez symulator, przyjęte bez skutku (awaria aktuatora)                                                                                             |
| `latency_ticks_mean`, `faults`                   | średnie opóźnienie akcji, liczba awarii                                                                                                                                               |

Rozstrzyganie konfliktów i koszt LLM dojdą w fazach 3–4, kiedy w logu będą wiadomości agent–agent i wywołania LLM.

```bash
# podsumowanie w terminalu (wzorce działają też w PowerShellu)
python eval/summarize.py "runs/seed*"

# zapis wyników do eval/results/ (trafiają do repozytorium) i porównanie z przebiegami bez agentów
python eval/summarize.py "runs/agent_s*" --baseline "runs/bez_agentow_s*"   --out eval/results/faza2/agent --save-logs
```

`--out` zapisuje `runs.csv`, `summary.json` i `summary.md`, a `--save-logs` dodatkowo spakowane logi
(ok. 140 KB na przebieg) i konfigurację. `--baseline` porównuje koszt i dyskomfort parami z tym samym
seedem i scenariuszem, więc różnica wynika tylko z działania agentów. Opcje `--tol` (tolerancja komfortu)
i `--deadline` (termin komendy) zmieniają progi. Zapisane wyniki można przeliczyć ponownie:
`python eval/summarize.py "eval/results/faza2/bez_agentow/runs/*"`.

Przebiegi odniesienia bez agentów (wieczór filmowy, seedy 1–3):

```bash
for s in 1 2 3; do python simulator/sim.py --offline --seed $s --run-id bez_agentow_s$s; done
# PowerShell: foreach ($s in 1..3) { python simulator/sim.py --offline --seed $s --run-id bez_agentow_s$s }
python eval/summarize.py "runs/bez_agentow_s*" --out eval/results/faza2/bez_agentow --save-logs
```

| Metryka                | Średnia ± odch. std. (n = 3)           |
| ---------------------- | -------------------------------------- |
| koszt [PLN / 6 h]      | 28,51 ± 0,71                           |
| energia [kWh]          | 27,79 ± 0,72                           |
| dyskomfort [min-osoby] | 758 ± 175 (72 ± 16% czasu w domu)      |
| trafność komend        | 0% (nikt nie wykonuje komendy o 20:00) |

To punkt odniesienia dla agentów: wszystkie pokoje grzeją do 21 °C, także puste, a wieczorne preferencje
mieszkańców to 22–23 °C, stąd duży dyskomfort. Wyniki są w `eval/results/faza2/bez_agentow/`.

Przebiegi z agentem regułowym (te same seedy i scenariusz, agenci z `--keep-running`, tempo 0,5 s na krok):

```bash
python eval/summarize.py "runs/agent_s*" --baseline "runs/bez_agentow_s*" --out eval/results/faza2/agent --save-logs
```

| Metryka                | Bez agentów     | Agent regułowy | Zmiana (parami, ten sam seed)  |
| ---------------------- | --------------- | -------------- | ------------------------------ |
| koszt [PLN / 6 h]      | 28,51 ± 0,71    | 24,74 ± 1,12   | −13,2% (−15,8 / −12,2 / −11,6) |
| energia [kWh]          | 27,79 ± 0,72    | 24,40 ± 0,93   | −12%                           |
| dyskomfort [min-osoby] | 758 ± 175 (72%) | 533 ± 25 (51%) | −225 (−450 / −100 / −125)      |
| niepożądane akcje      | 0               | 2,3 ± 0,6      |                                |
| akcje (odrzucone)      | 0               | 24 ± 2 (0%)    |                                |
| trafność komend        | 0%              | 0%             |                                |

Agent jest jednocześnie tańszy i wygodniejszy od odniesienia: grzeje do 22 °C pokoje, w których ktoś jest,
i obniża nastawę w pustych. Wszystkie niepożądane akcje (7 w 3 przebiegach) pochodzą z reguły R2: nastawa
18 °C w pokoju dziecka, które śpi (5), i w salonie podczas filmu (2), bo czujnik ruchu nie widzi osób bez
ruchu. To znane ograniczenie agenta. Trafność komend wynosi 0%, bo agent nie obsługuje komend głosowych.
Wyniki są w `eval/results/faza2/agent/`.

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
- **MAS klasyczny (Patryk Skowron):**
  - **Faza 2 (Claude Code):** pomoc przy napisaniu agenta regułowego (`agents/rule_agent.py`,
    `agents/run_rule_agents.py`, `config/agents.json`), testów `tests/test_rule_agent.py` i opisu agenta
    w sekcji „Agenci i ewaluacja” oraz przy porównaniu kilku zestawów progów reguł w przebiegach
    z seedami 1–3. Wybór reguł i progów zatwierdził autor.
- **Wizualizator (Maciej Trzaskacz):**
  - **Codex (GPT 6.1 Sol):** pomoc przy podłączeniu MQTT do serwera Next.js, implementacji interfejsu
    opartego na stanie symulatora oraz sprawdzeniu kompilacji, logiki zdarzeń i widoków responsywnych.
- **MAS + LLM (Serhii Zeliuk):**
  - **Codex (GPT 6.2 Astra):** przeanalizowanie systemu i ustalenie reguł integracji LLM z resztą systemu.

## Wkład indywidualny

- **Wizualizator (Maciej Trzaskacz):**
  - **Faza 2:** wizualizator Next.js z podglądem stanu domu przez MQTT, sterowanie symulacją (pauza, wznowienie, tempo) i wysyłanie poleceń do agentów.
  - **Faza 3:** wywoływanie awarii z panelu, przełączanie między stanem symulacji a odczytami czujników oraz dziennik decyzji agentów z uzasadnieniami i wynikiem walidacji.
