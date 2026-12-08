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
- `simulator/README.md` – dokumentacja symulatora
- `docs/OR-faza1.pptx` – prezentacja fazy 1

---

## Struktura

```
docker-compose.yml     broker MQTT (Mosquitto)
simulator/sim.py       symulator: model środowiska, seed, szum, logi JSONL
config/                parametry przebiegu (sim.json) oraz dom i mieszkańcy (house.json)
scenarios/             scenariusze testowe
agents/rule_agent.py   przykładowy agent regułowy (wariant klasyczny)
contracts/api.md       kontrakt API: tematy MQTT i formaty JSON (szablon do faz 1–5)
eval/summarize.py      metryki per przebieg + średnia i odchylenie z wielu przebiegów
runs/                  wyniki przebiegów (nie commitujemy)
```

## Uruchomienie (ok. 5 minut)

Wymagania: Python 3.10+, Docker (albo dowolny broker MQTT na localhost:1883).

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
docker compose up -d                                  # broker MQTT

# terminale 1 i 2: agenci
python agents/rule_agent.py --room sala_101
python agents/rule_agent.py --room sala_102

# terminal 3: symulator (agenci kończą pracę razem z nim)
python simulator/sim.py --seed 1 --run-id seed1
```

Powtórzcie dla kilku seedów (np. 1–5), a potem:

```bash
python eval/summarize.py runs/*
```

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
  - **Faza 2 (Claude Opus 5.5 w Claude Code):** pomoc przy pisaniu kodu symulatora i testów według tej
    specyfikacji, przy sprawdzaniu zgodności z `contracts/api.md` i przy redagowaniu `simulator/README.md`.
    Kod napisany w Claude Code dodatkowo sprawdzał Claude Opus 5.5 w trybie medium.
    Decyzje o modelu, parametrach i niejasnościach specyfikacji podejmował autor.
    Kod został przejrzany i przetestowany.
