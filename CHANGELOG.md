# Zmiany w kontrakcie

## 2026-12-14 (faza 3)
- `or/agents/<agent_id>/msg`: temat zaczyna działać. `<agent_id>` to odbiorca, a do wszystkich pisze się na
  `or/agents/all/msg`. Dodano tabelę rodzajów treści (`content.type`) i listę priorytetów konfliktów.
  Powód: w fazie 2 format koperty był ustalony, ale nie było wiadomo, czyja jest skrzynka i co jest w `content`.
- Nowy temat `or/agents/<agent_id>/status` (zachowywany, z testamentem MQTT).
  Powód: pozostali agenci muszą wiedzieć, że któryś proces padł, i przejść na działanie zastępcze.
- Powody odrzucenia mają postać `<kod>:<czego dotyczy>`, np. `missing_field:reason`, `out_of_range:setpoint`.
  Powód: uwaga prowadzącego po fazie 2. Sam kod nie mówi agentowi (ani LLM), co poprawić.
- Nowy powód `stale_command:tick` i parametr `max_action_age_ticks` w `config/sim.json`.
  Powód: uwaga prowadzącego po fazie 2. Rozkaz oparty na starym stanie świata nie może zostać wykonany.
- `or/actuators/<actuator_id>/set`: pole `tick` znów jest wymagane (`int`, było `int | null`).
  Powód: bez kroku decyzji nie da się sprawdzić, czy rozkaz jest przeterminowany. Wszyscy nasi agenci je wysyłają.
- Ustalono kolejność walidacji: format i urządzenie, pola, typ, zakres, wiek rozkazu, a stan urządzenia na końcu.
  Powód: uwaga prowadzącego po fazie 2. Błędna komenda nie może dostać mylącego powodu.
- `or/viewer/state` → `sim/truth/state`.
  Powód: uwaga prowadzącego po fazie 2. Prawdziwy stan świata jest pod osobnym prefiksem, niedostępnym dla agentów.
- `or/sim/control`: nowa komenda `noise` z polem `params`.
  Powód: zakłócenia ze scenariusza S4 (szum, gubienie próbek, opóźnienie) muszą dać się włączyć na żywo.

## 2026-12-12
- `or/actuators/<actuator_id>/set`: zmieniono zapis pola `tick` na `int | null`.
  Powód: zgodność z istniejącą implementacją i testami — krok decyzji agenta nie jest
  wymagany do wykonania akcji.
- Tabela tematów MQTT: każdy temat ma oznaczenie `[F2]` (działa w fazie 2) albo `[F3]`
  (dojdzie w fazie 3: `or/agents/<agent_id>/msg`). Formaty bez zmian.
  Powód: czytelniejsze oznaczenie zakresu fazy 2 w kontrakcie (wymaganie fazy 2).
- Dodano plik `docs/llm.md` opisujący zasadę działania MAS + LMM w fazie 4.

## 2026-12-08
- Nowy temat `or/actuators/<actuator_id>/ack`: symulator odpowiada na każdą akcję potwierdzeniem
  albo odrzuceniem (`accepted`, `reason`). Opisano też listę powodów odrzucenia.
  Powód: wymaganie fazy 2 (symulator odpowiada potwierdzeniem albo odrzuceniem z powodem).
  Agent z LLM w fazie 4 musi wiedzieć, że jego akcję odrzucono, żeby przejść na reguły.
- `or/sim/control`: nowa komenda `fault` (pola `fault`, `target`, `duration_ticks`), która włącza awarię
  czujnika albo aktuatora w trakcie przebiegu. Agenci tego tematu nie używają.
  Powód: na demo fazy 2 trzeba włączyć zakłócenie na żywo.
- Dodano informację, które tematy działają w fazie 2: wszystkie tematy symulatora.
  `or/agents/<agent_id>/msg` dojdzie w fazie 3 razem z agentami MAS. Formaty bez zmian.
  Powód: wymaganie fazy 2 (oznaczenie zakresu fazy 2 w kontrakcie).

## 2026-12-07
- `blinds_<room>`: rolety przesuwają się o 50% na krok zamiast 10%. Format i dozwolone wartości bez zmian.
  Powód: scenariusz „wieczór filmowy” oczekuje rolet w salonie na 0–10% najpóźniej 5 kroków po komendzie
  (`deadline_ticks: 5`). Przy 10% na krok zjazd ze 100% trwał 10 kroków, więc żaden agent nie mógł
  spełnić tego warunku.
- `or/sensors/<sensor_id>`: doprecyzowano znaczenie pola `tick`. To krok pomiaru, a nie publikacji.
  Przy opóźnieniu (`delay_ticks`) odczyt z kroku t przychodzi w kroku t+k z `tick = t`.
  Format wiadomości bez zmian. Powód: agent musi wiedzieć, ile lat ma odczyt.
