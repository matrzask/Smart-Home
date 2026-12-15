# Wariant A: klasyczny MAS (faza 3)

System wieloagentowy bez AI. Każdy agent to osobny proces, który zna dom tylko z wiadomości MQTT
(`contracts/api.md`) i rozmawia z innymi według jednego protokołu. Kod: `agents/mas/`, parametry:
`config/agents.json`, sceny i słownik komend: `config/scenes.json`, `config/commands.json`.

## Agenci i role

| Agent (proces) | Rola | Wejście | Wyjście |
|---|---|---|---|
| `room_agent_<pokój>` × 6 | percepcja: kto jest w pokoju, temperatura, stan czujników | czujniki pokoju i ruch w korytarzu | `inform room_state` do wszystkich |
| `command_agent` | komenda domownika → intencja (słowa kluczowe) | `or/user/command` | `request intent` do koordynatora |
| `coordinator` | sceny, aktywne ustalenia, rozstrzyganie konfliktów | stany pokoi, propozycje, intencje | `accept`/`reject`, `request settings`, `inform scene` |
| `light_agent`, `blinds_agent`, `heating_agent`, `audio_agent` | jeden rodzaj urządzeń w całym domu: czego chcą, wykonanie, kontrola skutku | stany pokoi, czujniki potwierdzeń, `ack` | `propose`, rozkazy `or/actuators/<id>/set` |

Wszystkie rozkazy dla symulatora wysyłają tylko agenci urządzeń i zawsze po sprawdzeniu walidatorem
(`agents/mas/safety.py`). Uruchomienie: `python agents/run_mas.py` (12 procesów).

## Protokół

Koperta i rodzaje treści są w `contracts/api.md` (sekcja „Rozmowy agentów”). Temat `or/agents/<odbiorca>/msg`,
wiadomości do wszystkich na `or/agents/all/msg`. Cała rozmowa ma jedno `conversation_id`.

**Komenda** (seed 101, krok 180; każda wiadomość ma jeszcze `tick` i to samo `conversation_id`):

```json
[
 {"performative": "request", "sender": "command_agent", "receiver": "coordinator", "content": {"type": "intent", "intents": [{"intent": "scene", "scene": "MOVIE", "room": "salon"}], "room": "salon", "text": "Przygotuj dom na wieczór filmowy"}, "reason": "„Przygotuj dom na wieczór filmowy”: rozpoznano: MOVIE (salon)"},
 {"performative": "inform", "sender": "coordinator", "receiver": "all", "content": {"type": "scene", "room": "salon", "scene": "MOVIE"}, "reason": "początek sceny MOVIE"},
 {"performative": "request", "sender": "coordinator", "receiver": "light_agent", "content": {"type": "settings", "actions": [{"actuator_id": "light_salon", "value": {"on": true, "brightness": 20}, "priority": "command", "ttl_ticks": 150, "reason": "scena MOVIE: światło 20%"}], "scene": "MOVIE", "room": "salon"}, "reason": "scena MOVIE"},
 {"performative": "accept", "sender": "light_agent", "receiver": "coordinator", "content": {"type": "settings_result", "accepted": ["light_salon"], "rejected": []}, "reason": "przyjęte: light_salon"},
 {"performative": "inform", "sender": "coordinator", "receiver": "command_agent", "content": {"type": "command_result", "status": "done", "accepted": ["light_salon", "blinds_salon", "audio_salon"], "rejected": []}, "reason": "komenda wykonana"}
]
```

(Pominięte: takie same `request settings` i `accept` dla rolet i audio.) Intencje mają postać
`{"intent": "scene", "scene", "room"}`, `{"intent": "set", "device", "rooms", "value"}`,
`{"intent": "adjust", "device", "rooms", "delta"}` („jaśniej”, „cieplej”) albo `{"intent": "release", "rooms"}`
(koniec sceny); opcjonalne `ttl_ticks` mówi, jak długo komenda ma obowiązywać („zostaw światło na noc”). Rozkazy idą w tym samym kroku,
symulator wykonuje je w następnym.

**Konflikt** w trakcie filmu. Agent światła widzi ciemny, zajęty pokój i proponuje komfortowe 70%:

```json
{"performative": "propose", "sender": "light_agent", "receiver": "coordinator", "content": {"type": "proposal", "actuator_id": "light_salon", "value": {"on": true, "brightness": 70}, "priority": "comfort"}, "reason": "ktoś jest, a jest ciemno (0 lx)"}
{"performative": "reject", "sender": "coordinator", "receiver": "light_agent", "content": {"type": "decision", "actuator_id": "light_salon", "value": {"on": true, "brightness": 70}, "priority": "comfort", "conflict": {"priority": "command", "source": "scena MOVIE", "reason": "scena MOVIE: światło 20%"}}, "reason": "komenda (scena MOVIE) jest ważniejsza niż komfort"}
```

## Koordynacja

Mechanizm to **rozstrzyganie konfliktów priorytetów przez koordynatora** na wspólnej tablicy ustaleń.

1. Ustalenie (claim) to wartość urządzenia z priorytetem i terminem. Powstaje z komendy domownika
   (priorytet `command`, termin sceny), z ręcznej zmiany termostatu i z przyjętej propozycji.
2. Agenci urządzeń w krokach decyzyjnych (`decision_period_ticks` = 5) mówią, czego chcą: `propose` z priorytetem
   `safety`, `comfort` albo `energy`. Nie znają ustaleń, więc konflikt rozstrzyga ktoś, kto widzi cały dom.
3. Koordynator zbiera propozycje z kroku `t` i w kroku `t+1` rozstrzyga je jedną decyzją: przyjmuje, gdy żadne
   silniejsze ustalenie (bezpieczeństwo > komenda > komfort > energia) nie wymaga innej wartości. Odrzucenie mówi,
   z czym propozycja się zderzyła (`conflict`). Ten sam agent wraca z odrzuconą propozycją dopiero po wygaśnięciu ustalenia.
4. Komenda: koordynator rozwija ją na ustawienia, rozsyła `request settings` do agentów urządzeń
   (każdy odpowiada `settings_result`) i zbiera wynik w `command_result`. Milczący agent to `partial`.

W ewaluacji koordynator rozstrzyga średnio od 6 (krótki scenariusz z awarią) do 35 (S2) konfliktów na przebieg, wszystkie zgodnie z kolejnością priorytetów
(`conflicts_ok_pct` = 100%, liczone przez ewaluator niezależnie od agentów).

## Najważniejsze reguły

**Percepcja** (`beliefs.py`, `room_agent.py`):
- *Obecność* to prawdopodobieństwo z prostego filtru Bayesa. Ruch podnosi `p`, cisza ją obniża. Słabiej działa
  to w nocy i w trakcie filmu, bo wtedy ludzie prawie się nie ruszają. Żeby wyjść z pokoju, trzeba przejść przez
  korytarz: dopóki tam cicho, pokój nie robi się pusty. Dwa progi (0,7 i 0,2) chronią przed migotaniem.
  Pojedynczy fałszywy alarm nie zmienia trybu.
- *Temperatura* to średnia z 7 ostatnich odczytów bez skrajnych.
- *Stan każdego czujnika*: `ok`, `stale` (stary odczyt), `offline` (milczy), `frozen` (6 identycznych odczytów,
  a prawdziwy czujnik zawsze szumi). Wiek liczony jest od kroku pomiaru. Stałe opóźnienie (S4: 3 kroki) to nie awaria.
- *Tryb pokoju*: `OCCUPIED`, `EMPTY`, `NIGHT` (sypialnie w godzinach snu), `MOVIE` (scena), `UNKNOWN` (brak danych).

**Agenci urządzeń** (`policies/device_rules.py`), pierwsza pasująca reguła:

| Urządzenie | Reguła |
|---|---|
| ogrzewanie | pokój poniżej 14 °C → 18 °C (bezpieczeństwo); okno otwarte 3 min → 16 °C (energia); `UNKNOWN` → 21 °C (bez oszczędzania na ślepo); `NIGHT` → 20 °C; zajęty → komfort zależny od pory (21,75 / 22,5 / 20 °C); cały dom pusty 30 min → 17 °C; pokój pusty 10 min → 20,5 °C |
| światło | korytarz nocą z ruchem → 20% (bezpieczeństwo); pusty pokój → zgaś (energia); `NIGHT` → zgaś (energia); zajęty i ciemno → 70% (komfort) |
| rolety | 7:00–17:30 odsłonięte, wieczorem zasłonięte (komfort); przegrzanie w dzień → 40% |
| audio | grające w pustym pokoju od 10 min → wyłącz (energia) |

Płytka obniżka dla pustego pokoju i głęboka dla pustego domu wynikają z fizyki: grzejniki nagrzewają wychłodzony pokój
tylko o ok. 1–1,5 °C na godzinę.

**Walidator** (`safety.py`) przed każdym rozkazem sprawdza po kolei:
1. format;
2. czy urządzenie istnieje;
3. typ;
4. zakres;
5. wiek decyzji (`stale_decision:tick`);
6. priorytety (`priority_conflict:<priorytet>`);
7. zasady domu: oszczędzanie nie gasi światła w zajętym pokoju (`unsafe:light_off_occupied`) i nie schodzi poniżej 19 °C
   przy domownikach (`unsafe:setpoint_occupied`).

Kody z punktów 1–4 są takie same jak w symulatorze. Tym samym walidatorem koordynator sprawdza całą swoją decyzję.

**Odporność:**

| Sytuacja | Reakcja |
|---|---|
| Rozkaz przyjęty, a czujnik potwierdzenia nie pokazuje zmiany po 4 krokach | jedna ponowiona próba, potem awaria `stuck`: zgłoszenie do koordynatora, przerwa 30 kroków. Koordynator dopasowuje scenę (zablokowane rolety w trakcie filmu, więc światło 10% zamiast 20%) |
| Odrzucenie przez symulator: `stale_command` | decyzja od nowa |
| Odrzucenie przez symulator: `out_of_range` | jedna próba z wartością przyciętą do zakresu |
| Odrzucenie przez symulator: inny powód | ta wartość nie wraca do końca przebiegu |
| Padnięcie procesu | broker ogłasza je testamentem MQTT, a brak odpowiedzi w terminie (2 kroki) daje ten sam skutek. Bez koordynatora agenci urządzeń wykonują swoje propozycje sami, pilnując zapamiętanych komend, a `command_agent` sam rozwija scenę. Po powrocie koordynator dostaje od nich ustalenia (`inform claims`). Bez agenta pokoju jego pokój jest `UNKNOWN` |

Seria z koordynatorem zabitym w 120. kroku: `eval/results/faza3/padniecie_koordynatora/`.

## Punkt wymiany na fazę 4

- Moduł decyzyjny każdego agenta to obiekt z `decide(beliefs) -> decyzja` (`agents/mas/policies/`).
- Wybór jest w `config/agents.json`: `"policy": {"default": "rules", "command_agent": "rules", "coordinator": "rules"}`.
- `beliefs` i decyzja to słowniki JSON. Decyzja koordynatora ma format z `docs/llm.md` (`{"actions": [...]}`).
- Terminy, rozmowy, priorytety, walidator i wysyłanie rozkazów są poza polityką, więc LLM ich nie obejdzie.
- Kadencja `decision_period_ticks` jest w configu. Komendy domowników oba warianty obsługują od razu.

## Odstępstwa od fazy 1

| Faza 1 (slajd 05) | Teraz | Dlaczego |
|---|---|---|
| priorytety: bezpieczeństwo, komenda, energia, komfort | bezpieczeństwo > komenda > **komfort > energia** | tak mówi metryka na slajdzie 07 i scenariusz S3; slajd 05 był z nimi sprzeczny |
| walidator jako osobny SafetyAgent (`docs/llm.md`) | biblioteka w koordynatorze i agentach urządzeń | jeden proces walidatora byłby wąskim gardłem: jego padnięcie zatrzymałoby wszystkie rozkazy |
| komenda czeka na krok decyzyjny (`docs/llm.md`) | komendy od razu | przy kadencji 5 i terminie komendy 5 kroków żaden wariant nie mógłby zdążyć (poprawione w `docs/llm.md`) |
| sceny: film | MOVIE, NIGHT, MORNING, AWAY | scenariusze S1 i S3 mają poranek, wyjście i noc |
| LightAgent: jasność, kolor | tylko jasność | żaden scenariusz ani metryka nie używa koloru |
| agenci urządzeń mają tylko proste reguły | proponują, a decyduje koordynator | bez rozmowy nie byłoby koordynacji (wymaganie fazy 3) |

## Gdzie wariant A radzi sobie źle

Wyniki: `eval/results/faza3/summary.md` (seedy 1–5). Każdy punkt to kandydat na hipotezę dla fazy 4.

1. **Komendy potoczne: 10%** (S2; proste 100%, naturalne 80%). Słowa kluczowe nie rozumieją narzekań
   („zimno mi tutaj”, „trochę za jasno”), wyjątków („wyłącz wszystko oprócz kuchni”), liczebników słownie
   („dwudziestu czterech stopni”) ani kontekstu („u małego”). To H1.
2. **Koszt w krótkich scenariuszach wieczornych spada tylko o 1–5%**, przy 12% w całej dobie (S1). Reguły nie znają
   nawyków: nie obniżają z wyprzedzeniem, nie dogrzewają przed powrotem i nie korzystają z tańszej strefy G12.
   Agent z fazy 2 jest wieczorem tańszy, ale kosztem dużo większego dyskomfortu. To H2.
3. **Niepożądane akcje rosną w trudnych warunkach**: 2,0 w S1, 3,6 w S4, a z martwym koordynatorem 4,4 (S1).
   Wszystkie to oszczędzanie w pokoju, w którym ktoś jest: zgaszone światło albo obniżona nastawa. Obecność i sen
   agent wnioskuje tylko z ruchu i z godziny, więc myli się przy kimś, kto długo siedzi bez ruchu, a w sypialni
   po 22:30 gasi światło osobie, która jeszcze czyta. To H3.
4. **Stałe godziny snu**: dziecko, które zaśnie przed 20:30, bywa uznane za nieobecne. W weekend domownicy śpią
   dłużej niż w godzinach z configu. Reguły się tego nie nauczą.
5. **Nocne światło w korytarzu** reaguje po fakcie: przejście trwa minutę, a decyzje zapadają co 5 minut.
