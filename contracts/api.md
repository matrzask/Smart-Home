# Kontrakt API: symulator ↔ agenci (Smart Home)

To jest umowa między symulatorem a agentami. Oba warianty MAS (klasyczny i z LLM)
korzystają z **tego samego** kontraktu: tych samych czujników i tych samych akcji.
Zmiana kontraktu po fazie 1 wymaga krótkiego uzasadnienia w CHANGELOG.md.

**Zakres fazy 3:** działają wszystkie tematy z tabeli. `[F2]` to tematy z fazy 2, `[F3]` doszły w fazie 3.

## Dom

Pomieszczenia (`<room>`): `salon`, `kuchnia`, `sypialnia`, `pokoj_dziecka`, `lazienka`, `korytarz`.
Mieszkańcy (syntetyczni): 2 rodziców + dziecko (liczba i profile w `config/house.json`).
Krok symulacji: 1 min czasu symulacji, domyślnie ok. 2 s czasu rzeczywistego (`tick_real_seconds`).

## Tematy MQTT

| Temat | Kierunek | Kto publikuje | Treść (JSON) | QoS |
| --- | --- | --- | --- | --- |
| `or/clock` [F2] | sym → agenci | symulator | `{"tick": int, "sim_time": ISO-8601}` | 0 |
| `or/control` [F2] | sym → agenci | symulator | `{"event": "start" \| "stop", "run_id": str}` | 1 |
| `or/sensors/<sensor_id>` [F2] | sym → agenci | symulator | `{"tick": int, "sim_time": str, "value": number, "unit": str}` | 0 |
| `or/user/command` [F2] | sym → agenci | symulator (skrypt scenariusza) lub wizualizator (na żywo) | `{"tick": int, "room": str, "text": str, "source": "script" \| "live"}` | 1 |
| `or/actuators/<actuator_id>/set` [F2] | agenci → sym | agent | `{"value": bool \| number \| object, "agent_id": str, "tick": int, "reason": str}` | 1 |
| `or/actuators/<actuator_id>/ack` [F2] | sym → agenci | symulator | `{"tick": int, "sim_time": str, "agent_id": str \| null, "request_tick": int \| null, "accepted": bool, "reason": str}` | 1 |
| `or/agents/<agent_id>/msg` [F3] | agent → agent | agent | `{"performative": "inform" \| "request" \| "accept" \| "reject" \| "propose", "sender": str, "receiver": str, "conversation_id": UUID, "content": object, "tick": int, "reason": str}` | 1 |
| `or/agents/<agent_id>/status` [F3] | agent → wszyscy | agent albo broker (last will) | `{"agent_id": str, "role": str, "status": "online" \| "offline"}`, wiadomość zachowywana (retain) | 1 |
| `or/sim/control` [F2] | wizualizator → sym | wizualizator / operator | `{"cmd": "pause" \| "resume" \| "speed" \| "fault" \| "noise", "factor": number, "fault": str, "target": str, "duration_ticks": int, "params": object}` | 1 |
| `sim/truth/state` [F3] | sym → wizualizator | symulator | pełny prawdziwy stan świata (ten sam format co zdarzenie `state` w `events.jsonl`) | 0 |

**Agenci nie subskrybują niczego pod `sim/truth/` ani nie publikują na `or/sim/control`.**
Prawdziwy stan świata (np. faktyczna liczba osób) ma osobny prefiks `sim/truth/`, a wszystko, co agenci
mogą znać, jest pod `or/`. Symulator subskrybuje `or/agents/+/msg` i `or/agents/+/status` tylko po to,
żeby zapisać rozmowy w `events.jsonl`. Nie wpływają one na świat.

## Rozmowy agentów

`<agent_id>` w temacie `or/agents/<agent_id>/msg` to **odbiorca** (jego skrzynka). Wiadomości do wszystkich
idą na `or/agents/all/msg` z `"receiver": "all"`. Odpowiedź ma to samo `conversation_id` co pytanie.

Identyfikatory agentów wariantu klasycznego: `room_agent_<room>` (6), `command_agent`, `coordinator`,
`light_agent`, `blinds_agent`, `heating_agent`, `audio_agent`.

Rodzaj treści jest w `content.type`:

| `content.type` | Performatyw | Kto → komu | Pozostałe pola `content` |
| --- | --- | --- | --- |
| `room_state` | inform | room_agent → all | `room`, `mode` (`OCCUPIED`, `EMPTY`, `NIGHT`, `MOVIE`, `UNKNOWN`), `p_occupied`, `empty_ticks`, `temp_c`, `temp_status` (`ok`, `stale`, `offline`, `frozen`), `temp_age`, `motion_status`, `lux`, `lux_status`, `window_open`, `door_open` |
| `intent` | request | command_agent → coordinator | `room`, `text`, `intents` |
| `not_understood` | inform | command_agent → all | `room`, `text` |
| `settings` | request | coordinator → agent urządzeń | `room`, `scene`, `actions`: lista `{actuator_id, value, priority, ttl_ticks, reason}` |
| `settings_result` | accept, reject | agent urządzeń → coordinator | `accepted`: lista `actuator_id`, `rejected`: lista `{actuator_id, reason}` |
| `proposal` | propose | agent urządzeń → coordinator | `actuator_id`, `value`, `priority` |
| `decision` | accept, reject | coordinator → agent urządzeń | `actuator_id`, `value`, `priority`, `conflict`: null albo `{priority, source, reason}` ustalenia, z którym propozycja się zderzyła |
| `device_fault` | inform | agent urządzeń → coordinator | `actuator_id`, `status` (`stuck`, `rejected`, `ok`), `detail` |
| `manual_change` | inform | agent urządzeń → coordinator | `actuator_id`, `value`, `ttl_ticks` |
| `claims` | inform | agent urządzeń → coordinator | `claims`: lista `{actuator_id, value, priority, until_tick, source}` |
| `scene` | inform | coordinator → all | `room`, `scene` (null = scena się skończyła) |
| `command_result` | inform | coordinator → command_agent | `status` (`done`, `partial`, `failed`), `accepted`, `rejected` |

Priorytety konfliktów (`priority`), od najważniejszego: `safety` > `command` > `comfort` > `energy`.

Na wiadomość `request` albo `propose` ze złym formatem odbiorca odpowiada `reject` z `content.type`
`format_error` i powodem z nazwą pola, np. `missing_field:conversation_id`.

## Czujniki

| sensor_id | Jednostka | Zakres | Szum / błędy | Częstotliwość |
| --- | --- | --- | --- | --- |
| `temp_<room>` | °C | -10…40 | szum Gaussa σ = 0,3 °C, gubienie 2% próbek | co krok |
| `motion_<room>` | 0/1 | 0…1 | PIR: pomija osobę bez ruchu (p_miss), fałszywe alarmy (p_fp), gubienie 2% | co krok |
| `lux_<room>` | lx | 0…2000 | szum Gaussa 5%, gubienie 2% | co krok |
| `door_<room>` | 0/1 (1 = otwarte) | 0…1 | rzadkie przekłamania | przy zmianie + co 10 kroków |
| `window_<room>` | 0/1 (1 = otwarte) | 0…1 | rzadkie przekłamania | przy zmianie + co 10 kroków |
| `light_level_<room>` | % | 0…100 | potwierdzenie stanu lampy | co krok |
| `blinds_<room>` | % (100 = odsłonięte) | 0…100 | potwierdzenie położenia rolet | co krok |
| `setpoint_<room>` | °C | 16…26 | potwierdzenie nastawy termostatu | co krok |
| `audio_volume_<room>` | % | 0…100 | potwierdzenie stanu audio | co krok |
| `weather_temp_out` | °C | -25…40 | jak z API pogodowego: aktualizacja co 15 kroków | co 15 kroków |
| `weather_cloud` | 0…1 | 0…1 | jw. | co 15 kroków |
| `weather_rain` | 0/1 | 0…1 | jw. | co 15 kroków |
| `price_now` | PLN/kWh | > 0 | brak (taryfa G12, deterministyczna) | co krok |
| `energy_total` | kWh | ≥ 0 | brak | co krok |

Zakłócenia (parametry w `config/sim.json`, zależne od seeda): szum Gaussa, gubienie próbek
(`dropout_prob`), opóźnienie publikacji o k kroków, awarie wstrzykiwane ze scenariusza
albo na żywo przez `or/sim/control` (czujnik zamarza na N kroków albo milknie; aktuator ignoruje rozkaz). Każda awaria trafia
do logu jako zdarzenie `fault`. Zgubiona próbka nie jest publikowana. Poziom szumu też da się zmienić na żywo:
`{"cmd": "noise", "params": {"temp_sd_c": 0.6, "dropout_prob": 0.1, "delay_ticks": 3}}` (nazwy jak w `config/sim.json`, sekcja `noise`).
Pole `tick` w wiadomości czujnika to krok pomiaru. Przy opóźnieniu jest mniejsze niż bieżący krok
z `or/clock`, więc agent może policzyć wiek odczytu.

Taryfa G12: strefa tańsza i droższa; godziny stref i ceny są w `config/sim.json`
i są jawne dla agentów (mogą je znać z góry).

## Aktuatory

| actuator_id | Dozwolone wartości | Efekt w modelu | Odrzucenie, gdy |
| --- | --- | --- | --- |
| `light_<room>` | `{"on": bool, "brightness": 0–100, "color": "#RRGGBB"}` | natychmiast: lux w pokoju + zużycie energii | nieznany pokój, brightness poza 0–100, zły format koloru |
| `blinds_<room>` | number 0–100 (100 = odsłonięte) | przesuw 50% na krok; wpływa na światło dzienne i zysk ciepła od słońca | pokój bez okna, wartość poza 0–100 |
| `thermostat_<room>` | number 16–26 (°C) | grzejnik dąży do nastawy z bezwładnością; zużycie energii | `korytarz`, wartość poza 16–26 |
| `audio_<room>` | `{"on": bool, "volume": 0–100, "scene": "music" \| "movie" \| "news" \| "off"}` | natychmiast; zużycie energii | pokój bez głośnika, nieznana scena, volume poza 0–100 |

Rolety: `salon`, `kuchnia`, `sypialnia`, `pokoj_dziecka`. Głośniki: `salon`, `kuchnia`, `pokoj_dziecka`.

## Zasady

- Agent zna świat **tylko** z wiadomości MQTT (żadnego importowania stanu symulatora).
- Akcja nieprawidłowa jest odrzucana i logowana (`"accepted": false`, powód odrzucenia): to dane do ewaluacji.
- Na każdą akcję symulator odpowiada na `or/actuators/<actuator_id>/ack` w kroku, w którym ją sprawdził.
  `tick` to ten krok, `request_tick` to `tick` z wiadomości agenta (null, gdy go nie było,
  miał typ inny niż liczba całkowita albo JSON był zły).
- `reason` to `ok` albo powód odrzucenia w postaci `<kod>:<czego dotyczy>`. Pierwszy błąd wygrywa, w tej kolejności:

  | Powód | Kiedy |
  | --- | --- |
  | `invalid_json` | to nie jest obiekt JSON |
  | `unknown_actuator:<rodzaj>`, `unknown_room:<pokój>`, `no_such_device:<actuator_id>` | nie ma takiego urządzenia |
  | `missing_field:<pole>` | brak albo puste `agent_id`, `reason`, `value` lub `tick` |
  | `invalid_value:<pole>` | zły typ, np. `invalid_value:brightness`; także `invalid_value:tick` dla kroku z przyszłości |
  | `out_of_range:<pole>` | wartość poza zakresem, np. `out_of_range:setpoint` |
  | `stale_command:tick` | rozkaz starszy niż `max_action_age_ticks` kroków (`config/sim.json`) |

  Nazwy pól wartości: `setpoint` (termostat), `position` (rolety), `on`, `brightness`, `color` (światło),
  `on`, `volume`, `scene` (audio).
- `accepted: true` znaczy, że rozkaz przeszedł walidację, a nie że urządzenie zadziałało. Awarię aktuatora agent
  wykrywa z czujników potwierdzeń, tak jak w prawdziwym domu.
- Każdy komunikat agenta ma pole `reason` (krótkie uzasadnienie decyzji).
- Akcja dotarła z opóźnieniem? Symulator loguje, ile kroków po zdarzeniu przyszła (metryka czasu reakcji).
- Ten sam seed daje ten sam przebieg świata (pogoda, mieszkańcy, szum, awarie); osobne generatory
  losowe sprawiają, że akcje agentów nie zmieniają zachowania mieszkańców.
- Komendy ze skryptu mają w logu (nie w MQTT) zapisany oczekiwany efekt, czyli prawdę do ewaluacji.
