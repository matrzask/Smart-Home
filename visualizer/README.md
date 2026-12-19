# Wizualizator Smart Home

Wizualizator w Next.js pokazuje stan symulowanego domu na żywo. Serwer łączy się
z brokerem MQTT i subskrybuje temat `sim/truth/state` (prawdziwy stan domu, poza
drzewem `or/`, którego agenci nie widzą). Przeglądarka otrzymuje
aktualizacje przez Server-Sent Events (SSE) pod `/api/state`. Serwer subskrybuje
też `or/sensors/+`, `or/clock` i `or/control` na potrzeby widoku odczytów,
`or/actuators/+/set` i `or/actuators/+/ack` na potrzeby decyzji agentów oraz
`or/agents/+/msg` i `or/agents/+/status` na potrzeby rozmów i paska agentów.
Wizualizator udostępnia pełną
wiadomość w postaci sformatowanego JSON-u.

## Uruchomienie

W katalogu wizualizatora uruchom:

```sh
npm install
npm run dev
```

Otwórz http://localhost:3000. Domyślny adres brokera MQTT to
`mqtt://127.0.0.1:1883`. Aby go zmienić, ustaw `MQTT_URL` w pliku `.env.local`
w tym katalogu. Git ignoruje ten plik:

```dotenv
MQTT_URL=mqtt://127.0.0.1:1883
```

Po zmianie zmiennej środowiskowej uruchom ponownie serwer Next.js. Przeglądarka
nie łączy się bezpośrednio z MQTT, więc broker nie musi nasłuchiwać po WebSocket.
Każda otwarta strona wizualizatora ma własną subskrypcję MQTT. Zamknięcie strony
rozłącza odpowiadającego jej klienta MQTT. Po zerwaniu połączenia z brokerem lub
przeglądarką połączenie jest automatycznie wznawiane.

Gdy broker już działa, uruchom symulator w drugim terminalu z głównego katalogu
repozytorium:

```powershell
.\.venv\Scripts\python.exe .\simulator\sim.py --seed 1 --run-id viewer-demo
```

W systemach Linux i macOS użyj polecenia `.venv/bin/python simulator/sim.py --seed 1 --run-id viewer-demo`.
Nie używaj opcji `--offline`, ponieważ wyłącza publikowanie wiadomości MQTT.
Ustawienie `publish_viewer_state` w konfiguracji symulatora musi mieć wartość
`true` (domyślną).

Strona rozróżnia połączenie z brokerem od odbierania stanu symulacji: broker może
działać, nawet gdy symulator jest wyłączony. Wiadomości ze stanem nie są
zachowywane przez brokera, dlatego nowo otwarta strona czeka na kolejny
opublikowany krok. Gdy symulacja przestanie nadawać, ostatni odebrany JSON i czas
jego odbioru pozostają widoczne. Samo połączenie z brokerem nie pozwala ustalić,
czy symulator działa, czy jest wstrzymany.

## Sprawdzanie kodu

```sh
npm run lint
npm run build
```

## Panel wizualizatora

Panel pokazuje na żywo temperaturę, obecność domowników, oświetlenie, rolety,
ogrzewanie, audio, pogodę, zużycie energii, koszt i aktywne awarie. Wybierz pokój,
aby zobaczyć jego urządzenia, lub przełącz widok między warstwą oświetlenia
a warstwą temperatury. Pełny JSON znajdziesz w rozwijanej sekcji diagnostycznej.

Przełącznik **Stan symulacji / Odczyty MQTT** zmienia źródło danych tylko na
mapie i w szczegółach pokoju. W trybie odczytów ikona PIR zastępuje licznik
osób. Brak próbki nie oznacza wartości zero. Ikona zegara oznacza nieaktualny
pomiar; po najechaniu, ustawieniu fokusu lub dotknięciu pokazuje czas pomiaru
i wiek w krokach symulacji. Ostrzeżenie pojawia się po przekroczeniu 3 kroków,
a dla drzwi i okien po przekroczeniu 12 kroków (domyślny odstęp to 10).
Nieaktualny odczyt nie jest potwierdzeniem awarii. Pauza nie zwiększa wieku próbki.

Dziennik zdarzeń pokazuje zaobserwowane zmiany stanu w bieżącej sesji przeglądarki
(do 60 wpisów), a nie decyzje agentów ani przypuszczalne przyczyny zmian.
Zakładka **Decyzje agentów** pokazuje ostatnie 60 akcji odebranych na żywo z MQTT: urządzenie, wartość, uzasadnienie agenta i wynik walidacji symulatora. Wynik zmienia się z „Oczekuje” na „Przyjęta” lub „Odrzucona” po nadejściu potwierdzenia. Przyjęcie nie potwierdza fizycznego wykonania akcji. Historia nie jest odtwarzana po odświeżeniu i zeruje się przy starcie nowego przebiegu.

Zakładka **Rozmowy agentów** pokazuje wiadomości z `or/agents/+/msg` zgrupowane po
`conversation_id` (do 60 rozmów). Każda rozmowa ma tytuł, nadawcę i odbiorcę pierwszej
wiadomości, uzasadnienie (`reason`) i wynik, np. „Przyjęta”, „Odrzucona”, „Czeka”.
Przy odrzuconej propozycji z polem `content.conflict` widać, z jakim ustaleniem
(priorytet, źródło, powód) się zderzyła. Po rozwinięciu widać każdą wiadomość:
performatyw, nadawcę → odbiorcę, krok, treść i uzasadnienie. Stany pokoi
(`room_state`) są domyślnie ukryte; pokazuje je przełącznik nad listą (mają osobny limit 60,
żeby nie wypychały rozmów). Nieznana treść jest pokazywana jako JSON.

Filtrowanie według pokoju działa lokalnie we wszystkich trzech zakładkach. Po 10 sekundach bez aktualizacji
pojawia się ostrzeżenie, ale nie oznacza ono, że symulator został wstrzymany
lub zatrzymany.

Pasek **Agenci** pod podsumowaniem domu pokazuje 12 agentów wariantu klasycznego
(`room_agent_<pokój>` × 6, `command_agent`, `coordinator`, `light_agent`,
`blinds_agent`, `heating_agent`, `audio_agent`) ze stanem z `or/agents/+/status`:
zielona kropka to „działa”, czerwony kwadrat to „nie działa” (z godziną symulacji,
jeśli zmiana przyszła na żywo), szara obwódka to „nie zgłosił się”. Statusy są
zachowywane przez brokera, a „offline” po awarii procesu publikuje broker z testamentu
MQTT, więc zatrzymany agent jest widoczny także po odświeżeniu strony. Agenci spoza
listy, którzy zgłoszą status, pojawiają się w grupie „Inni”.

Przyciski wstrzymania i wznowienia wysyłają polecenia przez `POST /api/control`
na temat MQTT `or/sim/control`. Panel **Symuluj awarię**, umieszczony pod
formularzem polecenia dla agentów, korzysta z tego samego endpointu. Wybierz
pokój, typ awarii, pasujące urządzenie i czas trwania w minutach symulacji
(jedna minuta to jeden krok). Potwierdzenie wysłania oznacza tylko, że broker
odebrał polecenie. Żeby sprawdzić, czy awaria zaczęła działać, zajrzyj do sekcji
aktywnych awarii. Pod formularzem są przyciski **Trudne warunki** i **Normalne
warunki**, które wysyłają `{"cmd": "noise", "params": {...}}` z parametrami szumu
czujników dla całego domu (`temp_sd_c`, `lux_rel_sd`, `dropout_prob`, `delay_ticks`,
`pir_detect_prob`, `pir_false_prob`; normalne: 0,3 / 0,05 / 0,02 / 0 / 0,95 / 0,01,
trudne: 0,6 / 0,1 / 0,1 / 3 / 0,8 / 0,02). Serwer przyjmuje tylko te parametry.

Przełącznik tempa obsługuje wartości od 0,1× do 20×. Początkowo pokazuje 1× bez
wysyłania polecenia; dopiero zmiana wyboru wysyła nowe tempo. Symulator nie
raportuje bieżącego tempa ani stanu wstrzymania. Osobne przyciski wstrzymania
i wznowienia pozwalają wznowić symulację nawet po odświeżeniu strony. Panel nie
ma przycisku resetowania, ponieważ symulator nie obsługuje takiej komendy MQTT.

Formularz polecenia dla agentów wysyła żądanie `POST /api/command`. Serwer
publikuje wiadomość na `or/user/command` z numerem wyświetlanego kroku i polem
`source: "live"`. Sprawdza poprawność pokoju, numeru kroku i treści polecenia
(tekst nie może być pusty ani przekraczać 2000 znaków). Aby wykonać polecenie,
agenci muszą być uruchomieni.

Oba endpointy czekają na potwierdzenie QoS 1 od brokera i zwracają błąd, gdy
żądanie jest niepoprawne lub broker jest niedostępny. Sukces oznacza dostarczenie
do brokera, a nie wykonanie polecenia przez symulator lub agentów. Broker nie
zachowuje tych wiadomości, a nieudane żądania nie są automatycznie ponawiane.
Wybór pokoju i warstwy widoku pozostaje lokalny. Strumień stanu nie wskazuje,
który wariant MAS jest aktywny.
