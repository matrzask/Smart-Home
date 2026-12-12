# Podsumowanie przebiegów

Scenariusz: wieczor_filmowy. Przebiegi: 3. Tolerancja komfortu ±1.0 °C, domyślny termin komendy 3 kroki.

| run_id | seed | agents | command_accuracy_pct | reaction_ticks | cost_pln | energy_kwh | discomfort_min | discomfort_pct | unwanted_actions | actions | rejected_pct | faults |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| agent_s1 | 1 | rule_agent_kuchnia, rule_agent_lazienka, rule_agent_pokoj_dziecka, rule_agent_salon, rule_agent_sypialnia | 0.00 | – | 23.69 | 23.47 | 510 | 48.43 | 2 | 23 | 0.00 | 1 |
| agent_s2 | 2 | rule_agent_kuchnia, rule_agent_lazienka, rule_agent_pokoj_dziecka, rule_agent_salon, rule_agent_sypialnia | 0.00 | – | 24.62 | 24.39 | 560 | 53.08 | 3 | 23 | 0.00 | 1 |
| agent_s3 | 3 | rule_agent_kuchnia, rule_agent_lazienka, rule_agent_pokoj_dziecka, rule_agent_salon, rule_agent_sypialnia | 0.00 | – | 25.91 | 25.33 | 530 | 50.72 | 2 | 26 | 0.00 | 1 |

| metryka | średnia | odch. std. | n |
|---|---|---|---|
| command_accuracy_pct | 0.00 | 0.00 | 3 |
| reaction_ticks | – | – | 0 |
| reaction_s | – | – | 0 |
| energy_kwh | 24.40 | 0.93 | 3 |
| cost_pln | 24.74 | 1.12 | 3 |
| cost_pln_day | 98.97 | 4.47 | 3 |
| discomfort_min | 533.33 | 25.17 | 3 |
| discomfort_pct | 50.74 | 2.32 | 3 |
| unwanted_actions | 2.33 | 0.58 | 3 |
| actions | 24 | 1.73 | 3 |
| rejected | 0 | 0.00 | 3 |
| rejected_pct | 0.00 | 0.00 | 3 |
| ineffective_actions | 0 | 0.00 | 3 |
| latency_ticks_mean | 1 | 0.00 | 3 |
| faults | 1 | 0.00 | 3 |

Względem przebiegów odniesienia (ten sam seed i scenariusz):

| run_id | odniesienie | zmiana kosztu % | zmiana dyskomfortu [min] |
|---|---|---|---|
| agent_s1 | bez_agentow_s1 | -15.81 | -450 |
| agent_s2 | bez_agentow_s2 | -12.24 | -100 |
| agent_s3 | bez_agentow_s3 | -11.63 | -125 |
