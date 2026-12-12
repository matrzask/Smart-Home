# Zmiany w kontrakcie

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
- `or/sensors/<sensor_id>`: doprecyzowano znaczenie pola `tick`. To krok pomiaru, a nie publikacji.
  Przy opóźnieniu (`delay_ticks`) odczyt z kroku t przychodzi w kroku t+k z `tick = t`.
  Format wiadomości bez zmian. Powód: agent musi wiedzieć, ile lat ma odczyt.
