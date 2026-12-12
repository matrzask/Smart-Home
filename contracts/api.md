# Kontrakt API: symulator ↔ agenci (Smart Home)

To jest umowa między symulatorem a agentami. Oba warianty MAS (klasyczny i z LLM)
korzystają z **tego samego** kontraktu: tych samych czujników i tych samych akcji.
Zmiana kontraktu po fazie 1 wymaga krótkiego uzasadnienia w CHANGELOG.md.

**Zakres fazy 2:** działają wszystkie tematy symulatora, oznaczone w tabeli tematów jako `[F2]`.
`or/agents/<agent_id>/msg` (komunikacja agent–agent), oznaczony `[F3]`, dojdzie w fazie 3 razem z agentami MAS.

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
| `or/actuators/<actuator_id>/set` [F2] | agenci → sym | agent | `{"value": bool \| number \| object, "agent_id": str, "tick": int \| null, "reason": str}` | 1 |
| `or/actuators/<actuator_id>/ack` [F2] | sym → agenci | symulator | `{"tick": int, "sim_time": str, "agent_id": str \| null, "request_tick": int \| null, "accepted": bool, "reason": str}` | 1 |
| `or/agents/<agent_id>/msg` [F3] | agent → agent | agent | `{"performative": "inform" \| "request" \| "accept" \| "reject" \| "propose", "sender": str, "receiver": str, "conversation_id": UUID, "content": object, "tick": int, "reason": str}` | 1 |
| `or/sim/control` [F2] | wizualizator → sym | wizualizator / operator | `{"cmd": "pause" \| "resume" \| "speed" \| "fault", "factor": number, "fault": str, "target": str, "duration_ticks": int}` | 1 |
| `or/viewer/state` [F2] | sym → wizualizator | symulator | pełny prawdziwy stan świata (ten sam format co zdarzenie `state` w `events.jsonl`) | 0 |

**Agenci nie subskrybują `or/viewer/state` ani nie publikują na `or/sim/control`.**
`or/viewer/state` zawiera prawdę (np. faktyczną liczbę osób), której agenci nie mogą znać.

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
do logu jako zdarzenie `fault`. Zgubiona próbka nie jest publikowana.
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
  miał typ inny niż liczba całkowita — w tym bool — albo JSON był zły).
  `reason` to `ok` albo powód odrzucenia: `invalid_json`, `unknown_actuator`, `unknown_room`,
  `no_such_device`, `missing_field`, `invalid_value`, `out_of_range`. `accepted: true` znaczy, że rozkaz
  przeszedł walidację, a nie że urządzenie zadziałało: awarię aktuatora agent wykrywa z czujników potwierdzeń.
- Każdy komunikat agenta ma pole `reason` (krótkie uzasadnienie decyzji).
- Akcja dotarła z opóźnieniem? Symulator loguje, ile kroków po zdarzeniu przyszła (metryka czasu reakcji).
- Ten sam seed daje ten sam przebieg świata (pogoda, mieszkańcy, szum, awarie); osobne generatory
  losowe sprawiają, że akcje agentów nie zmieniają zachowania mieszkańców.
- Komendy ze skryptu mają w logu (nie w MQTT) zapisany oczekiwany efekt, czyli prawdę do ewaluacji.
