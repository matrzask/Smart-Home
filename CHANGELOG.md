# Zmiany w kontrakcie

## 2026-12-07
- `or/sensors/<sensor_id>`: doprecyzowano znaczenie pola `tick`. To krok pomiaru, a nie publikacji.
  Przy opóźnieniu (`delay_ticks`) odczyt z kroku t przychodzi w kroku t+k z `tick = t`.
  Format wiadomości bez zmian. Powód: agent musi wiedzieć, ile lat ma odczyt.
