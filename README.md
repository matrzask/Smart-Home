# Smart Home z inteligencją kontekstową

Projekt z przedmiotu Obliczenia rozpowszechnione (AGH, 2026/27). System wieloagentowy sterujący
inteligentnym domem w dwóch wariantach: klasyczny MAS (reguły) i MAS z LLM, porównywane
w tym samym symulatorze środowiska.

## Zespół

| Osoba | Rola |
| --- | --- |
| Jakub Sikora | symulator |
| Maciej Trzaskacz | wizualizator |
| Patryk Skowron | MAS klasyczny |
| Sergey Zeliuk | MAS z LLM |
| Adam Tokarz | ewaluacja |

## Dokumenty

- `contracts/api.md` – kontrakt API (tematy MQTT, czujniki, aktuatory)
- `CHANGELOG.md` – zmiany w kontrakcie od tagu `faza-1`
- `simulator/README.md` – dokumentacja symulatora
- `docs/OR-faza1.pptx` – prezentacja fazy 1

---

## Struktura

```
docker-compose.yml     broker MQTT (Mosquitto)
simulator/             symulator: dom, mieszkańcy, czujniki, zakłócenia, log JSONL
config/                parametry przebiegu (sim.json) oraz dom i mieszkańcy (house.json)
scenarios/             scenariusze testowe
tests/                 testy symulatora (pytest)
agents/rule_agent.py   przykładowy agent regułowy (wariant klasyczny)
contracts/api.md       kontrakt API: tematy MQTT i formaty JSON
CHANGELOG.md           zmiany w kontrakcie
eval/summarize.py      ewaluacja: metryki z prawdziwego stanu (events.jsonl), średnia i odchylenie
eval/results/          zapisane wyniki i spakowane logi przebiegów (np. eval/results/faza2/)
runs/                  wyniki przebiegów (nie commitujemy)
```

## Uruchomienie od zera

Wymagania: Python 3.10+, Docker (albo dowolny broker MQTT na localhost:1883).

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

### Seed i zakłócenia

Seed ustawia się flagą `--seed` albo kluczem `seed` w `config/sim.json`. Ten sam seed i ta sama
konfiguracja dają ten sam log prawdziwego stanu. Jak to sprawdzić, opisuje sekcja 8 w `simulator/README.md`.

Zakłócenia zmienia się w `config/sim.json`, bez zmiany kodu:

| Klucz | Domyślnie | Co robi |
|---|---|---|
| `noise.temp_sd_c` | 0.3 | szum czujnika temperatury [°C] |
| `noise.lux_rel_sd` | 0.05 | szum czujnika światła (względny) |
| `noise.dropout_prob` | 0.02 | szansa, że próbka zginie |
| `noise.delay_ticks` | 0 | o ile kroków spóźniają się odczyty |
| `noise.pir_detect_prob`, `noise.pir_false_prob` | 0.95, 0.01 | czujnik ruchu: wykrycie osoby, fałszywy alarm |
| `random_faults.prob_per_tick` | 0.0 | szansa na losową awarię w kroku (0 to wyłączone) |

Można również skopiować `config/sim.json` i uruchomić z `--config config/moj.json`.

Awarie czujników i urządzeń są w scenariuszach (np. `scenarios/awaria_czujnika.json`).
Awarię da się też włączyć w trakcie przebiegu:

```bash
docker compose exec broker mosquitto_pub -t or/sim/control \
  -m '{"cmd": "fault", "fault": "sensor_offline", "target": "motion_salon", "duration_ticks": 20}'
```

Rodzaje awarii to `sensor_freeze`, `sensor_offline` i `actuator_stuck`. Każda trafia do logu.

### Agenci i ewaluacja

```bash
# terminale 1 i 2: agenci
python agents/rule_agent.py --room sala_101
python agents/rule_agent.py --room sala_102

# terminal 3: symulator (agenci kończą pracę razem z nim)
python simulator/sim.py --seed 1 --run-id seed1
```

Powtórzcie dla kilku seedów (np. 1–5).

### Ewaluacja

`eval/summarize.py` liczy metryki z fazy 1 (slajd 07) z logu `runs/<id>/events.jsonl`. Liczy je
z prawdziwego stanu świata, a nie z pomiarów, które widzą agenci.

| Metryka | Jak liczona |
|---|---|
| `command_accuracy_pct` | % komend z oczekiwanym efektem (`expected` w scenariuszu), po których prawdziwy stan aktuatorów zgadza się z oczekiwanym najpóźniej po `deadline_ticks` krokach (domyślnie 3) |
| `reaction_ticks`, `reaction_s` | kroki (i sekundy) od komendy do pierwszej przyjętej akcji z poprawną wartością |
| `cost_pln`, `energy_kwh`, `cost_pln_day` | koszt i energia z `run_end`, koszt przeliczony na dobę |
| `discomfort_min`, `discomfort_pct` | minuty-osoby w pokojach z termostatem, w których temperatura odbiega od `pref_now_c` mieszkańca o więcej niż 1 °C |
| `unwanted_actions` | przyjęte akcje sprzeczne z prawdziwym stanem bez komendy w tym pokoju: zgaszenie światła przy kimś, kto nie śpi, albo nastawa w zajętym pokoju niższa niż preferencja obecnych − 1 °C |
| `actions`, `rejected_pct`, `ineffective_actions` | liczba akcji, odsetek odrzuconych przez symulator, przyjęte bez skutku (awaria aktuatora) |
| `latency_ticks_mean`, `faults` | średnie opóźnienie akcji, liczba awarii |

Rozstrzyganie konfliktów i koszt LLM dojdą w fazach 3–4, kiedy w logu będą wiadomości agent–agent i wywołania LLM.

```bash
# podsumowanie w terminalu (wzorce działają też w PowerShellu)
python eval/summarize.py "runs/seed*"

# zapis wyników do repozytorium (runs/ jest w .gitignore) i porównanie z przebiegami bez agentów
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

| Metryka | Średnia ± odch. std. (n = 3) |
|---|---|
| koszt [PLN / 6 h] | 28,51 ± 0,71 |
| energia [kWh] | 27,79 ± 0,72 |
| dyskomfort [min-osoby] | 758 ± 175 (72 ± 16% czasu w domu) |
| trafność komend | 0% (nikt nie wykonuje komendy o 20:00) |

To punkt odniesienia dla agentów: wszystkie pokoje grzeją do 21 °C, także puste, a wieczorne preferencje
mieszkańców to 22–23 °C, stąd duży dyskomfort. Wyniki są w `eval/results/faza2/bez_agentow/`.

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
    ze slajdu 07, testów `tests/test_eval.py` i sekcji „Ewaluacja” w README. Definicje metryk (tolerancja
    komfortu, termin komendy, co jest niepożądaną akcją) ustalił autor. Kod został przejrzany i przetestowany.
