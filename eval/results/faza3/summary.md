# Ewaluacja fazy 3

Warianty: bez_agentow, agent_f2, mas. Seedy: 1, 2, 3, 4, 5. Wersja: da53274c733ef0bf1a7b4138a65a097cb740942e.

W komórkach: średnia ± odchylenie standardowe (min–max) po seedach. Δ to różnica względem wariantu bez_agentow liczona parami na tych samych seedach.

## s1_dzien_roboczy

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| trafność komend [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy proste [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy naturalne [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| czas reakcji [kroki] | – | – | 1.00 ± 0.00 (1.00–1.00) | – | – |
| energia [kWh] | 121.32 ± 1.65 (119.51–123.11) | 108.81 ± 0.76 (108.14–110.08) | 109.24 ± 0.93 (108.33–110.65) | -12.52 ± 1.22 | -12.09 ± 1.31 |
| koszt energii [PLN] | 110.40 ± 1.25 (108.87–111.79) | 98.67 ± 0.67 (97.84–99.68) | 98.38 ± 0.65 (97.47–98.97) | -11.73 ± 1.07 | -12.01 ± 0.90 |
| dyskomfort [minuty-osoby] | 1353.60 ± 216.81 (1084.00–1580.00) | 1864.60 ± 91.34 (1749.00–1970.00) | 569.60 ± 49.76 (511.00–636.00) | +511.00 ± 228.67 | -784.00 ± 199.29 |
| dyskomfort [% czasu w pokojach] | 48.26 ± 7.73 (38.65–56.33) | 66.47 ± 3.26 (62.35–70.23) | 20.31 ± 1.77 (18.22–22.67) | +18.22 ± 8.15 | -27.95 ± 7.10 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 10.00 ± 2.00 (7.00–12.00) | 2.00 ± 1.87 (0.00–5.00) | +10.00 ± 2.00 | +2.00 ± 1.87 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 120.60 ± 4.72 (115.00–125.00) | 139.60 ± 10.67 (122.00–149.00) | +120.60 ± 4.72 | +139.60 ± 10.67 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 2318.60 ± 37.37 (2256.00–2353.00) | +0.00 ± 0.00 | +2318.60 ± 37.37 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 28.20 ± 5.76 (19.00–35.00) | +0.00 ± 0.00 | +28.20 ± 5.76 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -10.62 ± 0.88 | -10.88 ± 0.71 |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | bez_agentow | agent_f2 | mas |
|---|---|---|---|---|---|---|
| 52 | kuchnia | Włącz wiadomości w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 652 | pokoj_dziecka | Ustaw światło na 100 procent | prosta | 0/5 | 0/5 | 5/5 |
| 732 | kuchnia | Włącz muzykę w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 842 | salon | Przygotuj salon do filmu | naturalna | 0/5 | 0/5 | 5/5 |
| 966 | salon | Wyłącz wszystko w salonie, idziemy spać | naturalna | 0/5 | 0/5 | 5/5 |

## s2_komendy_potoczne

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| trafność komend [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 63.33 ± 0.00 (63.33–63.33) | +0.00 ± 0.00 | +63.33 ± 0.00 |
| – komendy proste [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy naturalne [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 80.00 ± 0.00 (80.00–80.00) | +0.00 ± 0.00 | +80.00 ± 0.00 |
| – komendy potoczne [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 10.00 ± 0.00 (10.00–10.00) | +0.00 ± 0.00 | +10.00 ± 0.00 |
| czas reakcji [kroki] | – | – | 1.00 ± 0.00 (1.00–1.00) | – | – |
| energia [kWh] | 29.11 ± 0.59 (28.42–29.87) | 26.98 ± 0.63 (26.29–27.63) | 26.93 ± 0.21 (26.69–27.13) | -2.14 ± 0.61 | -2.18 ± 0.41 |
| koszt energii [PLN] | 29.76 ± 0.52 (29.26–30.41) | 27.45 ± 0.69 (26.69–28.29) | 28.14 ± 0.22 (27.89–28.34) | -2.32 ± 0.77 | -1.63 ± 0.34 |
| dyskomfort [minuty-osoby] | 944.20 ± 33.94 (915.00–993.00) | 459.20 ± 40.96 (414.00–503.00) | 350.40 ± 7.44 (344.00–363.00) | -485.00 ± 44.22 | -593.80 ± 27.34 |
| dyskomfort [% czasu w pokojach] | 89.89 ± 3.13 (87.11–94.30) | 43.71 ± 3.76 (39.62–47.77) | 33.36 ± 0.69 (32.61–34.47) | -46.18 ± 4.30 | -56.53 ± 2.53 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 2.20 ± 0.45 (2.00–3.00) | 1.00 ± 1.00 (0.00–2.00) | +2.20 ± 0.45 | +1.00 ± 1.00 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 20.60 ± 2.30 (17.00–23.00) | 60.40 ± 4.34 (54.00–66.00) | +20.60 ± 2.30 | +60.40 ± 4.34 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 748.80 ± 19.80 (723.00–769.00) | +0.00 ± 0.00 | +748.80 ± 19.80 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 35.40 ± 3.65 (32.00–41.00) | +0.00 ± 0.00 | +35.40 ± 3.65 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -7.77 ± 2.56 | -5.45 ± 1.06 |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | bez_agentow | agent_f2 | mas |
|---|---|---|---|---|---|---|
| 4 | salon | Wyłącz radio w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 11 | pokoj_dziecka | Włącz muzykę | prosta | 0/5 | 0/5 | 5/5 |
| 17 | salon | Sąsiedzi zaglądają nam do okien | potoczna | 0/5 | 0/5 | 0/5 |
| 24 | salon | Zasłoń rolety w sypialni | prosta | 0/5 | 0/5 | 5/5 |
| 33 | salon | Ustaw światło na 60 procent | prosta | 0/5 | 0/5 | 5/5 |
| 46 | salon | Zimno mi tutaj | potoczna | 0/5 | 0/5 | 0/5 |
| 52 | kuchnia | Przydałoby się więcej światła nad blatem | naturalna | 0/5 | 0/5 | 5/5 |
| 61 | kuchnia | Ustaw ogrzewanie w kuchni na 20 stopni | prosta | 0/5 | 0/5 | 5/5 |
| 69 | pokoj_dziecka | Odsłoń mi okno, chcę zobaczyć, czy pada śnieg | naturalna | 0/5 | 0/5 | 5/5 |
| 78 | kuchnia | Puść mi wiadomości do gotowania | naturalna | 0/5 | 0/5 | 5/5 |
| 87 | salon | Trochę za jasno | potoczna | 0/5 | 0/5 | 0/5 |
| 98 | kuchnia | Gorąco tu jak w piecu | potoczna | 0/5 | 0/5 | 0/5 |
| 107 | pokoj_dziecka | Możesz trochę przyciszyć muzykę? Odrabiam lekcje | naturalna | 0/5 | 0/5 | 5/5 |
| 116 | salon | Włącz światło w sypialni | prosta | 0/5 | 0/5 | 5/5 |
| 124 | kuchnia | Nagrzej łazienkę do dwudziestu czterech stopni, będę kąpać małego | naturalna | 0/5 | 0/5 | 0/5 |
| 133 | kuchnia | Podnieś rolety w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 142 | salon | Zrób klimat do filmu | potoczna | 0/5 | 0/5 | 5/5 |
| 156 | salon | Nie słyszę, co oni mówią | potoczna | 0/5 | 0/5 | 0/5 |
| 188 | pokoj_dziecka | Może być już trochę ciemniej, mały zasypia | naturalna | 0/5 | 0/5 | 5/5 |
| 206 | pokoj_dziecka | Zgaś światło | prosta | 0/5 | 0/5 | 5/5 |
| 223 | salon | Ustaw u małego dwadzieścia stopni na noc | potoczna | 0/5 | 0/5 | 0/5 |
| 235 | salon | Ciszej, bo obudzimy małego | naturalna | 0/5 | 0/5 | 5/5 |
| 252 | salon | Koniec filmu, a tu ciemno jak w jaskini | potoczna | 0/5 | 0/5 | 0/5 |
| 260 | salon | Wyłącz dźwięk w salonie | prosta | 0/5 | 0/5 | 5/5 |
| 279 | sypialnia | Zrób tu trochę chłodniej do spania | naturalna | 0/5 | 0/5 | 5/5 |
| 288 | salon | Oczy mnie bolą od tej lampy | potoczna | 0/5 | 0/5 | 0/5 |
| 297 | sypialnia | Do czytania wystarczy mi mała lampka | naturalna | 0/5 | 0/5 | 0/5 |
| 316 | kuchnia | Wyłącz wszystko oprócz kuchni | potoczna | 0/5 | 0/5 | 0/5 |
| 327 | kuchnia | Ustaw temperaturę w salonie na 17 stopni | prosta | 0/5 | 0/5 | 5/5 |
| 349 | kuchnia | Idę spać, pogaś światła w całym domu | naturalna | 0/5 | 0/5 | 5/5 |

## s3_konflikt_priorytetow

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| trafność komend [%] | 16.67 ± 0.00 (16.67–16.67) | 16.67 ± 0.00 (16.67–16.67) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +83.33 ± 0.00 |
| – komendy proste [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy naturalne [%] | 50.00 ± 0.00 (50.00–50.00) | 50.00 ± 0.00 (50.00–50.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +50.00 ± 0.00 |
| komendy spełnione już w chwili wypowiedzenia | 1.00 ± 0.00 (1.00–1.00) | 1.00 ± 0.00 (1.00–1.00) | 1.00 ± 0.00 (1.00–1.00) | +0.00 ± 0.00 | +0.00 ± 0.00 |
| czas reakcji [kroki] | – | – | 1.00 ± 0.00 (1.00–1.00) | – | – |
| energia [kWh] | 33.15 ± 0.54 (32.52–33.99) | 28.84 ± 0.15 (28.65–29.08) | 31.78 ± 0.15 (31.60–31.97) | -4.31 ± 0.62 | -1.37 ± 0.47 |
| koszt energii [PLN] | 27.79 ± 0.39 (27.38–28.39) | 23.97 ± 0.08 (23.90–24.10) | 26.88 ± 0.10 (26.74–27.01) | -3.82 ± 0.40 | -0.92 ± 0.34 |
| dyskomfort [minuty-osoby] | 610.80 ± 156.33 (462.00–793.00) | 683.20 ± 103.64 (589.00–838.00) | 329.20 ± 6.50 (319.00–335.00) | +72.40 ± 158.03 | -281.60 ± 152.34 |
| dyskomfort [% czasu w pokojach] | 56.56 ± 14.47 (42.78–73.43) | 63.26 ± 9.60 (54.54–77.59) | 30.48 ± 0.60 (29.54–31.02) | +6.70 ± 14.63 | -26.07 ± 14.11 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 4.60 ± 1.14 (3.00–6.00) | 1.20 ± 0.45 (1.00–2.00) | +4.60 ± 1.14 | +1.20 ± 0.45 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 30.80 ± 5.93 (23.00–37.00) | 31.40 ± 2.41 (28.00–34.00) | +30.80 ± 5.93 | +31.40 ± 2.41 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 618.40 ± 7.64 (608.00–628.00) | +0.00 ± 0.00 | +618.40 ± 7.64 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 27.80 ± 1.10 (27.00–29.00) | +0.00 ± 0.00 | +27.80 ± 1.10 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -13.73 ± 1.24 | -3.30 ± 1.16 |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | bez_agentow | agent_f2 | mas |
|---|---|---|---|---|---|---|
| 16 | kuchnia | Ustaw ogrzewanie w kuchni na 23 stopnie | prosta | 0/5 | 0/5 | 5/5 |
| 32 | salon | Przygotuj salon do filmu | naturalna | 0/5 | 0/5 | 5/5 |
| 51 | pokoj_dziecka | Zostaw mi zapalone światło na noc | naturalna | 5/5 (5) | 5/5 (5) | 5/5 (5) |
| 84 | salon | Ustaw światło w salonie na 50 procent | prosta | 0/5 | 0/5 | 5/5 |
| 131 | salon | Zgaś światło w salonie | prosta | 0/5 | 0/5 | 5/5 |
| 201 | sypialnia | Włącz światło w korytarzu na całą noc | prosta | 0/5 | 0/5 | 5/5 |

## s4_zaklocenia

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| trafność komend [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy proste [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| – komendy naturalne [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| czas reakcji [kroki] | – | – | 1.00 ± 0.00 (1.00–1.00) | – | – |
| energia [kWh] | 121.32 ± 1.65 (119.51–123.11) | 109.16 ± 0.76 (108.39–110.35) | 112.06 ± 1.41 (110.73–114.27) | -12.16 ± 1.04 | -9.26 ± 1.33 |
| koszt energii [PLN] | 110.40 ± 1.25 (108.87–111.79) | 99.06 ± 0.58 (98.31–99.88) | 100.47 ± 1.80 (98.41–103.31) | -11.34 ± 1.05 | -9.93 ± 1.63 |
| dyskomfort [minuty-osoby] | 1353.60 ± 216.81 (1084.00–1580.00) | 1876.20 ± 241.92 (1477.00–2091.00) | 602.60 ± 73.53 (514.00–711.00) | +522.60 ± 278.46 | -751.00 ± 168.92 |
| dyskomfort [% czasu w pokojach] | 48.26 ± 7.73 (38.65–56.33) | 66.89 ± 8.62 (52.66–74.55) | 21.48 ± 2.62 (18.32–25.35) | +18.63 ± 9.93 | -26.77 ± 6.02 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 12.60 ± 0.55 (12.00–13.00) | 3.60 ± 1.67 (2.00–6.00) | +12.60 ± 0.55 | +3.60 ± 1.67 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 158.80 ± 5.07 (152.00–165.00) | 190.60 ± 10.99 (184.00–210.00) | +158.80 ± 5.07 | +190.60 ± 10.99 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| akcje bez skutku (zablokowane urządzenie) | 0.00 ± 0.00 (0.00–0.00) | 2.60 ± 2.51 (1.00–7.00) | 10.00 ± 1.22 (9.00–12.00) | +2.60 ± 2.51 | +10.00 ± 1.22 |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 2863.60 ± 15.40 (2849.00–2882.00) | +0.00 ± 0.00 | +2863.60 ± 15.40 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 25.00 ± 4.74 (18.00–31.00) | +0.00 ± 0.00 | +25.00 ± 4.74 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -10.26 ± 0.85 | -8.99 ± 1.45 |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | bez_agentow | agent_f2 | mas |
|---|---|---|---|---|---|---|
| 52 | kuchnia | Włącz wiadomości w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 652 | pokoj_dziecka | Ustaw światło na 100 procent | prosta | 0/5 | 0/5 | 5/5 |
| 732 | kuchnia | Włącz muzykę w kuchni | prosta | 0/5 | 0/5 | 5/5 |
| 842 | salon | Przygotuj salon do filmu | naturalna | 0/5 | 0/5 | 5/5 |
| 966 | salon | Wyłącz wszystko w salonie, idziemy spać | naturalna | 0/5 | 0/5 | 5/5 |

## wieczor_filmowy

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| trafność komend [%] | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 100.00 ± 0.00 (100.00–100.00) | +0.00 ± 0.00 | +100.00 ± 0.00 |
| czas reakcji [kroki] | – | – | 1.00 ± 0.00 (1.00–1.00) | – | – |
| energia [kWh] | 27.89 ± 0.58 (27.19–28.59) | 24.80 ± 0.86 (23.47–25.58) | 25.82 ± 0.30 (25.32–26.12) | -3.09 ± 0.72 | -2.07 ± 0.37 |
| koszt energii [PLN] | 28.52 ± 0.57 (28.05–29.33) | 25.23 ± 1.08 (23.69–26.39) | 27.09 ± 0.24 (26.70–27.35) | -3.29 ± 0.96 | -1.43 ± 0.45 |
| dyskomfort [minuty-osoby] | 759.80 ± 174.35 (588.00–960.00) | 510.20 ± 36.38 (473.00–560.00) | 208.00 ± 14.25 (197.00–233.00) | -249.60 ± 189.14 | -551.80 ± 166.00 |
| dyskomfort [% czasu w pokojach] | 72.32 ± 16.52 (56.05–91.17) | 48.57 ± 3.41 (45.05–53.08) | 19.80 ± 1.37 (18.67–22.19) | -23.75 ± 17.98 | -52.52 ± 15.74 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 1.80 ± 0.84 (1.00–3.00) | 1.00 ± 1.41 (0.00–3.00) | +1.80 ± 0.84 | +1.00 ± 1.41 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 24.20 ± 2.17 (22.00–27.00) | 44.80 ± 10.31 (31.00–57.00) | +24.20 ± 2.17 | +44.80 ± 10.31 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 628.20 ± 23.66 (591.00–651.00) | +0.00 ± 0.00 | +628.20 ± 23.66 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 8.00 ± 1.87 (6.00–11.00) | +0.00 ± 0.00 | +8.00 ± 1.87 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -11.53 ± 3.41 | -5.00 ± 1.47 |

Komendy: w ilu przebiegach wykonana (w nawiasie: w ilu oczekiwany stan panował już wcześniej).

| krok | pokój | komenda | poziom | bez_agentow | agent_f2 | mas |
|---|---|---|---|---|---|---|
| 180 | salon | Przygotuj dom na wieczór filmowy | – | 0/5 | 0/5 | 5/5 |

## awaria_czujnika

| metryka | bez_agentow | agent_f2 | mas | Δ agent_f2 | Δ mas |
|---|---|---|---|---|---|
| energia [kWh] | 32.07 ± 0.53 (31.38–32.74) | 29.40 ± 0.84 (28.50–30.32) | 30.42 ± 0.22 (30.11–30.60) | -2.67 ± 0.97 | -1.65 ± 0.51 |
| koszt energii [PLN] | 33.00 ± 0.52 (32.39–33.66) | 30.40 ± 0.81 (29.80–31.59) | 32.27 ± 0.23 (31.95–32.51) | -2.59 ± 1.05 | -0.73 ± 0.52 |
| dyskomfort [minuty-osoby] | 902.60 ± 121.66 (707.00–995.00) | 588.00 ± 96.64 (503.00–719.00) | 228.80 ± 41.14 (191.00–276.00) | -314.60 ± 138.31 | -673.80 ± 115.69 |
| dyskomfort [% czasu w pokojach] | 78.78 ± 10.41 (61.96–87.28) | 51.37 ± 8.70 (43.55–63.07) | 19.97 ± 3.59 (16.74–23.96) | -27.41 ± 11.89 | -58.80 ± 9.95 |
| niepożądane akcje | 0.00 ± 0.00 (0.00–0.00) | 2.60 ± 1.52 (1.00–4.00) | 2.40 ± 1.14 (1.00–4.00) | +2.60 ± 1.52 | +2.40 ± 1.14 |
| akcje agentów | 0.00 ± 0.00 (0.00–0.00) | 29.60 ± 7.30 (22.00–38.00) | 61.80 ± 12.46 (50.00–76.00) | +29.60 ± 7.30 | +61.80 ± 12.46 |
| odrzucone akcje [%] | – | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | – | – |
| wiadomości agent-agent | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 748.60 ± 44.56 (694.00–800.00) | +0.00 ± 0.00 | +748.60 ± 44.56 |
| konflikty priorytetów | 0.00 ± 0.00 (0.00–0.00) | 0.00 ± 0.00 (0.00–0.00) | 5.60 ± 4.51 (2.00–13.00) | +0.00 ± 0.00 | +5.60 ± 4.51 |
| konflikty rozstrzygnięte zgodnie z priorytetem [%] | – | – | 100.00 ± 0.00 (100.00–100.00) | – | – |
| zmiana kosztu [%] |  |  |  | -7.83 ± 3.13 | -2.19 ± 1.56 |
