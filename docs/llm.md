# Rola LLM w fazie 4

W fazie 4 `CommandAgent` użyje LLM do rozpoznania intencji domownika. Na podstawie intencji, pokoju i odczytów `CoordinatorAgent` poprosi model o propozycję ustawień urządzeń. Przykładowa odpowiedź dla polecenia „Przygotuj dom na wieczór filmowy” w salonie wygląda następująco.

```json
{
  "actions": [
    {"actuator_id": "light_salon", "value": {"on": true, "brightness": 20}, "reason": "Przyciemnienie światła do filmu"},
    {"actuator_id": "blinds_salon", "value": 0, "reason": "Zasłonięcie okien do projekcji"},
    {"actuator_id": "audio_salon", "value": {"on": true, "scene": "movie"}, "reason": "Włączenie dźwięku filmowego"}
  ]
}
```

Odpowiedź modelu to pojedynczy obiekt JSON z tablicą `actions`. Każda akcja zawiera identyfikator urządzenia, wartość zgodną z jego typem i krótkie tekstowe uzasadnienie. `{"actions":[]}` oznacza świadomą decyzję o braku zmian.

**Walidacja i wykonanie.** Deterministyczny walidator (`SafetyValidator` w `agents/mas/safety.py`, działa od fazy 3) sprawdzi format całej propozycji i zastosuje te same reguły co w wariancie klasycznym. Sprawdzi, czy pokój ma wskazane urządzenie, czy typ i zakres wartości są poprawne oraz czy akcja respektuje priorytety. Odrzuci np. nastawę termostatu powyżej 26 °C lub próbę wyłączenia audio dla oszczędności wbrew komendzie domownika. Dopiero po akceptacji agent urządzenia doda do `value` i `reason` własny `agent_id` oraz krok decyzji `tick` i wyśle rozkaz na `or/actuators/<actuator_id>/set`. Jeśli symulator odpowie na `…/ack` odrzuceniem, w następnym kroku decyzyjnym agent użyje reguł. [Kontrakt MQTT](../contracts/api.md)

**Wspólne warunki porównania.** Oba warianty dostaną te same czujniki MQTT (dla ogrzewania `temp_<room>`, `motion_<room>` i `setpoint_<room>`), te same komendy i ten sam zestaw akcji dla światła, rolet, termostatu i audio. Pełny stan z `sim/truth/state` służy wyłącznie wizualizatorowi. Oba warianty zdecydują po wiadomości `or/clock` w krokach `t` podzielnych przez `decision_period_ticks` (domyślnie co 5 minut symulacji), na podstawie odczytów do kroku `t−1`. Komenda domownika nie czeka na ten krok: oba warianty obsłużą ją od razu po odebraniu. (Zmiana z fazy 3: w scenariuszu `wieczor_filmowy` termin komendy to 5 kroków, więc przy czekaniu na kadencję żaden wariant nie mógłby zdążyć). Przebiegi porównamy parami przy tym samym scenariuszu, seedzie i tempie symulatora. [Konfiguracja kadencji](../config/agents.json)

**Fallback na reguły.** Przy błędnym JSON-ie, odrzuceniu propozycji przez walidator, braku odpowiedzi lub przekroczeniu limitu czasu agent uruchomi klasyczne reguły w tym samym kroku, na tych samych odczytach. Łączny limit czasu na wywołania LLM będzie krótszy niż rzeczywisty czas trwania kroku, z rezerwą na reguły, walidację i publikację przed `t+1`. Agent pominie spóźnioną odpowiedź i zapisze przyczynę przejścia na reguły w logu. Wynik reguł przejdzie przez ten sam walidator. Jeśli reguły nie wskażą akcji, agent pominie publikację.
