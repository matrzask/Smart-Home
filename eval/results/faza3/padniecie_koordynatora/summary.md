# Ewaluacja fazy 3

Warianty: mas. Seedy: 1, 2, 3, 4, 5. Wersja: 20a54ac40a13f8036b556983f65fec8d0359154c + niezapisane zmiany.

W komórkach: średnia ± odchylenie standardowe (min–max) po seedach. Nr to numer metryki z README.md (sekcja Metryki); brakujący numer to wiersz pominięty, bo w scenariuszu nie ma dla niego danych albo wszystkie warianty mają same zera.

Zatrzymane procesy: coordinator w kroku 120 (tylko w wariancie, który ma tego agenta).

## s1_dzien_roboczy

| nr | metryka | mas |
|---|---|---|
| 1 | trafność komend [%] | 100.00 ± 0.00 (100.00–100.00) |
| 2 | – komendy proste [%] | 100.00 ± 0.00 (100.00–100.00) |
| 3 | – komendy naturalne [%] | 100.00 ± 0.00 (100.00–100.00) |
| 6 | czas reakcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 7 | czas reakcji [s] | 2.00 ± 0.00 (2.00–2.00) |
| 8 | energia [kWh] | 109.11 ± 0.94 (108.24–110.52) |
| 9 | koszt energii [PLN] | 98.08 ± 0.65 (97.35–98.72) |
| 10 | koszt energii na dobę [PLN] | 98.08 ± 0.65 (97.35–98.72) |
| 12 | dyskomfort [minuty-osoby] | 572.20 ± 54.65 (505.00–631.00) |
| 13 | dyskomfort [% czasu w pokojach] | 20.40 ± 1.95 (18.00–22.50) |
| 14 | niepożądane akcje | 4.40 ± 2.30 (2.00–8.00) |
| 15 | akcje agentów | 145.80 ± 9.73 (131.00–155.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 21 | wiadomości agent-agent | 2041.80 ± 15.32 (2025.00–2060.00) |
| 22 | konflikty priorytetów | 3.20 ± 0.84 (2.00–4.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | mas |
|---|---|---|---|---|
| 52 | kuchnia | Włącz wiadomości w kuchni | prosta | 5/5 |
| 652 | pokoj_dziecka | Ustaw światło na 100 procent | prosta | 5/5 |
| 732 | kuchnia | Włącz muzykę w kuchni | prosta | 5/5 |
| 842 | salon | Przygotuj salon do filmu | naturalna | 5/5 |
| 966 | salon | Wyłącz wszystko w salonie, idziemy spać | naturalna | 5/5 |

## s2_komendy_potoczne

| nr | metryka | mas |
|---|---|---|
| 1 | trafność komend [%] | 63.33 ± 0.00 (63.33–63.33) |
| 2 | – komendy proste [%] | 100.00 ± 0.00 (100.00–100.00) |
| 3 | – komendy naturalne [%] | 80.00 ± 0.00 (80.00–80.00) |
| 4 | – komendy potoczne [%] | 10.00 ± 0.00 (10.00–10.00) |
| 6 | czas reakcji [kroki] | 1.16 ± 0.17 (1.00–1.40) |
| 7 | czas reakcji [s] | 2.32 ± 0.33 (2.00–2.80) |
| 8 | energia [kWh] | 27.00 ± 0.25 (26.65–27.35) |
| 9 | koszt energii [PLN] | 27.98 ± 0.23 (27.65–28.31) |
| 10 | koszt energii na dobę [PLN] | 111.94 ± 0.94 (110.59–113.23) |
| 12 | dyskomfort [minuty-osoby] | 351.80 ± 17.08 (331.00–377.00) |
| 13 | dyskomfort [% czasu w pokojach] | 33.49 ± 1.59 (31.52–35.73) |
| 14 | niepożądane akcje | 1.40 ± 0.89 (0.00–2.00) |
| 15 | akcje agentów | 60.60 ± 5.50 (55.00–69.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 21 | wiadomości agent-agent | 618.80 ± 13.83 (605.00–639.00) |
| 22 | konflikty priorytetów | 5.20 ± 0.45 (5.00–6.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | mas |
|---|---|---|---|---|
| 4 | salon | Wyłącz radio w kuchni | prosta | 5/5 |
| 11 | pokoj_dziecka | Włącz muzykę | prosta | 5/5 |
| 17 | salon | Sąsiedzi zaglądają nam do okien | potoczna | 0/5 |
| 24 | salon | Zasłoń rolety w sypialni | prosta | 5/5 |
| 33 | salon | Ustaw światło na 60 procent | prosta | 5/5 |
| 46 | salon | Zimno mi tutaj | potoczna | 0/5 |
| 52 | kuchnia | Przydałoby się więcej światła nad blatem | naturalna | 5/5 |
| 61 | kuchnia | Ustaw ogrzewanie w kuchni na 20 stopni | prosta | 5/5 |
| 69 | pokoj_dziecka | Odsłoń mi okno, chcę zobaczyć, czy pada śnieg | naturalna | 5/5 |
| 78 | kuchnia | Puść mi wiadomości do gotowania | naturalna | 5/5 |
| 87 | salon | Trochę za jasno | potoczna | 0/5 |
| 98 | kuchnia | Gorąco tu jak w piecu | potoczna | 0/5 |
| 107 | pokoj_dziecka | Możesz trochę przyciszyć muzykę? Odrabiam lekcje | naturalna | 5/5 |
| 116 | salon | Włącz światło w sypialni | prosta | 5/5 |
| 124 | kuchnia | Nagrzej łazienkę do dwudziestu czterech stopni, będę kąpać małego | naturalna | 0/5 |
| 133 | kuchnia | Podnieś rolety w kuchni | prosta | 5/5 |
| 142 | salon | Zrób klimat do filmu | potoczna | 5/5 |
| 156 | salon | Nie słyszę, co oni mówią | potoczna | 0/5 |
| 188 | pokoj_dziecka | Może być już trochę ciemniej, mały zasypia | naturalna | 5/5 |
| 206 | pokoj_dziecka | Zgaś światło | prosta | 5/5 |
| 223 | salon | Ustaw u małego dwadzieścia stopni na noc | potoczna | 0/5 |
| 235 | salon | Ciszej, bo obudzimy małego | naturalna | 5/5 |
| 252 | salon | Koniec filmu, a tu ciemno jak w jaskini | potoczna | 0/5 |
| 260 | salon | Wyłącz dźwięk w salonie | prosta | 5/5 |
| 279 | sypialnia | Zrób tu trochę chłodniej do spania | naturalna | 5/5 |
| 288 | salon | Oczy mnie bolą od tej lampy | potoczna | 0/5 |
| 297 | sypialnia | Do czytania wystarczy mi mała lampka | naturalna | 0/5 |
| 316 | kuchnia | Wyłącz wszystko oprócz kuchni | potoczna | 0/5 |
| 327 | kuchnia | Ustaw temperaturę w salonie na 17 stopni | prosta | 5/5 |
| 349 | kuchnia | Idę spać, pogaś światła w całym domu | naturalna | 5/5 |

## s3_konflikt_priorytetow

| nr | metryka | mas |
|---|---|---|
| 1 | trafność komend [%] | 100.00 ± 0.00 (100.00–100.00) |
| 2 | – komendy proste [%] | 100.00 ± 0.00 (100.00–100.00) |
| 3 | – komendy naturalne [%] | 100.00 ± 0.00 (100.00–100.00) |
| 5 | komendy spełnione już w chwili wypowiedzenia | 1.00 ± 0.00 (1.00–1.00) |
| 6 | czas reakcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 7 | czas reakcji [s] | 2.00 ± 0.00 (2.00–2.00) |
| 8 | energia [kWh] | 31.78 ± 0.15 (31.61–31.97) |
| 9 | koszt energii [PLN] | 26.84 ± 0.09 (26.74–26.97) |
| 10 | koszt energii na dobę [PLN] | 107.38 ± 0.37 (106.96–107.89) |
| 12 | dyskomfort [minuty-osoby] | 328.20 ± 6.50 (318.00–334.00) |
| 13 | dyskomfort [% czasu w pokojach] | 30.39 ± 0.60 (29.44–30.93) |
| 14 | niepożądane akcje | 1.20 ± 0.45 (1.00–2.00) |
| 15 | akcje agentów | 33.60 ± 3.51 (28.00–37.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 21 | wiadomości agent-agent | 554.40 ± 9.18 (543.00–568.00) |
| 22 | konflikty priorytetów | 9.60 ± 1.14 (8.00–11.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | mas |
|---|---|---|---|---|
| 16 | kuchnia | Ustaw ogrzewanie w kuchni na 23 stopnie | prosta | 5/5 |
| 32 | salon | Przygotuj salon do filmu | naturalna | 5/5 |
| 51 | pokoj_dziecka | Zostaw mi zapalone światło na noc | naturalna | 5/5 (5) |
| 84 | salon | Ustaw światło w salonie na 50 procent | prosta | 5/5 |
| 131 | salon | Zgaś światło w salonie | prosta | 5/5 |
| 201 | sypialnia | Włącz światło w korytarzu na całą noc | prosta | 5/5 |

## s4_zaklocenia

| nr | metryka | mas |
|---|---|---|
| 1 | trafność komend [%] | 100.00 ± 0.00 (100.00–100.00) |
| 2 | – komendy proste [%] | 100.00 ± 0.00 (100.00–100.00) |
| 3 | – komendy naturalne [%] | 100.00 ± 0.00 (100.00–100.00) |
| 6 | czas reakcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 7 | czas reakcji [s] | 2.00 ± 0.00 (2.00–2.00) |
| 8 | energia [kWh] | 111.97 ± 1.42 (110.65–114.18) |
| 9 | koszt energii [PLN] | 100.40 ± 1.81 (98.34–103.27) |
| 10 | koszt energii na dobę [PLN] | 100.40 ± 1.81 (98.34–103.27) |
| 12 | dyskomfort [minuty-osoby] | 600.20 ± 73.56 (512.00–709.00) |
| 13 | dyskomfort [% czasu w pokojach] | 21.40 ± 2.62 (18.25–25.28) |
| 14 | niepożądane akcje | 4.60 ± 1.14 (3.00–6.00) |
| 15 | akcje agentów | 194.00 ± 13.62 (181.00–217.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 18 | akcje bez skutku (zablokowane urządzenie) | 10.40 ± 1.14 (9.00–12.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 20 | awarie | 5.00 ± 0.00 (5.00–5.00) |
| 21 | wiadomości agent-agent | 2496.80 ± 15.27 (2478.00–2518.00) |
| 22 | konflikty priorytetów | 1.60 ± 0.89 (0.00–2.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | mas |
|---|---|---|---|---|
| 52 | kuchnia | Włącz wiadomości w kuchni | prosta | 5/5 |
| 652 | pokoj_dziecka | Ustaw światło na 100 procent | prosta | 5/5 |
| 732 | kuchnia | Włącz muzykę w kuchni | prosta | 5/5 |
| 842 | salon | Przygotuj salon do filmu | naturalna | 5/5 |
| 966 | salon | Wyłącz wszystko w salonie, idziemy spać | naturalna | 5/5 |

## wieczor_filmowy

| nr | metryka | mas |
|---|---|---|
| 1 | trafność komend [%] | 100.00 ± 0.00 (100.00–100.00) |
| 6 | czas reakcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 7 | czas reakcji [s] | 2.00 ± 0.00 (2.00–2.00) |
| 8 | energia [kWh] | 25.83 ± 0.16 (25.71–26.10) |
| 9 | koszt energii [PLN] | 26.94 ± 0.26 (26.65–27.34) |
| 10 | koszt energii na dobę [PLN] | 107.78 ± 1.05 (106.60–109.35) |
| 12 | dyskomfort [minuty-osoby] | 221.60 ± 16.20 (201.00–240.00) |
| 13 | dyskomfort [% czasu w pokojach] | 21.10 ± 1.52 (19.23–22.79) |
| 14 | niepożądane akcje | 1.40 ± 0.89 (0.00–2.00) |
| 15 | akcje agentów | 48.40 ± 10.41 (36.00–61.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 20 | awarie | 1.00 ± 0.00 (1.00–1.00) |
| 21 | wiadomości agent-agent | 560.40 ± 17.18 (536.00–583.00) |
| 22 | konflikty priorytetów | 1.40 ± 1.52 (0.00–4.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | mas |
|---|---|---|---|---|
| 180 | salon | Przygotuj dom na wieczór filmowy | – | 5/5 |

## awaria_czujnika

| nr | metryka | mas |
|---|---|---|
| 8 | energia [kWh] | 30.38 ± 0.19 (30.10–30.58) |
| 9 | koszt energii [PLN] | 32.22 ± 0.19 (31.95–32.41) |
| 10 | koszt energii na dobę [PLN] | 110.48 ± 0.65 (109.54–111.13) |
| 12 | dyskomfort [minuty-osoby] | 222.80 ± 42.70 (178.00–272.00) |
| 13 | dyskomfort [% czasu w pokojach] | 19.45 ± 3.72 (15.60–23.61) |
| 14 | niepożądane akcje | 4.00 ± 1.87 (1.00–6.00) |
| 15 | akcje agentów | 67.20 ± 13.07 (51.00–82.00) |
| 16 | odrzucone akcje | 0.00 ± 0.00 (0.00–0.00) |
| 17 | odrzucone akcje [%] | 0.00 ± 0.00 (0.00–0.00) |
| 19 | opóźnienie akcji [kroki] | 1.00 ± 0.00 (1.00–1.00) |
| 20 | awarie | 2.00 ± 0.00 (2.00–2.00) |
| 21 | wiadomości agent-agent | 655.20 ± 20.13 (634.00–684.00) |
| 22 | konflikty priorytetów | 1.60 ± 1.34 (1.00–4.00) |
| 23 | konflikty rozstrzygnięte zgodnie z priorytetem [%] | 100.00 ± 0.00 (100.00–100.00) |
| 24 | padnięcia agentów | 1.00 ± 0.00 (1.00–1.00) |
