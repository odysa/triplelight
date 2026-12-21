# WD2 price comparisons

## Verified inputs

| Receipt | SHA-256 |
| --- | --- |
| [training](training.json) | 1359ee7ad0cb46449ac05346e979561d5ff5d71c10d07f9a409b259a0e7073ec |
| [transfer](transfer.json) | 3ab9f80d4a374ced1b81aa7700172c91f7c7f40c3c8ba8e9b15a164183ecdb78 |
| [risk](risk.json) | fad29e80c92e913771f116df8db957ec7ced57877fe616b3f20deb0e133b6d73 |
| [offline](offline.json) | d3ca64aef81c1797bffc1d3c4a7e1dad92c923167e7c1e0aede40a54666a80f8 |

## Synthetic choice transferred to the evaluation cohorts

The comparator chooses among ten measured alternatives per ID and price. E counts deliveries and U distinct purchases. Ratios take the worst price on the pooled cohort or the worst ID. Excess at each price is additional work above per-ID selection. The first row for each cohort uses the frozen choice. The second shows the other pure training tie.

| Cohort | Eligible | Arm | E | U | Pooled | Worst ID | Excess 1 | Excess 4 | Excess 16 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| held | 45/54 | union-meeting | 149679 | 11022 | 1 | 1 | 0 | 0 | 0 |
| held | 45/54 | seal-meeting | 149679 | 11022 | 1 | 1 | 0 | 0 | 0 |
| tails | 15/15 | union-meeting | 215388 | 76296 | 2.823058 | 32.811891 | 139092 | 139092 | 139092 |
| tails | 15/15 | seal-meeting | 76296 | 76296 | 1 | 1 | 0 | 0 | 0 |
| tradeoff | 6/6 | union-meeting | 267410 | 5388 | 9.808891 | 10.929225 | 240148 | 240170 | 240266 |
| tradeoff | 6/6 | seal-meeting | 27262 | 5388 | 1.001487 | 1.031746 | 0 | 22 | 118 |
| costs-crj467-price1-ids | 10/10 | union-meeting | 602923 | 70890 | 1.070177 | 1.691252 | 31229 | 31229 | 31229 |
| costs-crj467-price1-ids | 10/10 | seal-meeting | 571694 | 70890 | 1.014747 | 1.015069 | 0 | 0 | 0 |
| costs-crj467-price1-http | 10/10 | union-meeting | 602923 | 70890 | 1.070177 | 1.691252 | 31229 | 31229 | 31229 |
| costs-crj467-price1-http | 10/10 | seal-meeting | 571694 | 70890 | 1.014747 | 1.015069 | 0 | 0 | 0 |

## Fitting to the observed alternatives

Paired and meeting each include six policies. Joint uses all twelve. Pooled gives every included ID one occurrence. The any_mix objective allows arbitrary ID frequencies. Pure ties are listed in selection order. Held columns score each query with its own leave-one-query-out choice. A dash marks a missing quantity or an empty list.

### costs-crj467-price1-ids

| Family | Objective | Omitted | Pure optima | Pure | Mixed | Held pure | Held mixed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| paired | pooled | — | seal-paired | 1.015748 | 1.015615 | 1.015748 | 1.016045 |
| paired | any_mix | — | seal-paired | 1.016119 | 1.015841 | 1.016119 | 1.018261 |
| meeting | pooled | — | seal-meeting | 1.014747 | 1.014648 | 1.014747 | 1.015026 |
| meeting | any_mix | — | seal-meeting | 1.015069 | 1.014828 | 1.015069 | 1.017222 |
| joint | pooled | — | seal-meeting | 1.014747 | 1.014648 | 1.014747 | 1.015026 |
| joint | any_mix | — | seal-meeting | 1.015069 | 1.014828 | 1.015069 | 1.017222 |

### costs-crj467-price1-http

| Family | Objective | Omitted | Pure optima | Pure | Mixed | Held pure | Held mixed |
| --- | --- | --- | --- | --- | --- | --- | --- |
| paired | pooled | — | seal-paired | 1.015748 | 1.015615 | 1.015748 | 1.016045 |
| paired | any_mix | — | seal-paired | 1.016119 | 1.015841 | 1.016119 | 1.018261 |
| meeting | pooled | — | seal-meeting | 1.014747 | 1.014648 | 1.014747 | 1.015026 |
| meeting | any_mix | — | seal-meeting | 1.015069 | 1.014828 | 1.015069 | 1.017222 |
| joint | pooled | — | seal-meeting | 1.014747 | 1.014648 | 1.014747 | 1.015026 |
| joint | any_mix | — | seal-meeting | 1.015069 | 1.014828 | 1.015069 | 1.017222 |

## Exact offline prefix comparisons

Only ordinary direct schedules enter the game. Each row uses the complete five-arm intersection on that model. The first table reports summed counts and their ratio to the corresponding summed cuts. The second gives worst-price fits and held-out scores. Independent prices can vary per ID. Arbitrary also varies ID frequencies. The last column gives the attainable held-out extrema over pure training ties under arbitrary frequencies.

### paired (costs-crj467-price1-ids, costs-crj467-price1-http)

Excluded IDs — —

| Arm | E | U | E/OPT | p=1 | p=4 | p=16 | U/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- |
| memo-paired | 668034 | 218097 | 1.625668 | 1.852606 | 2.362393 | 3.497041 | 5.716978 |
| union-paired | 605321 | 71016 | 1.473055 | 1.413996 | 1.363962 | 1.464880 | 1.861543 |
| weighted1-paired | 603524 | 156666 | 1.468682 | 1.589305 | 1.886618 | 2.616043 | 4.106687 |
| weighted4-paired | 571706 | 111511 | 1.391253 | 1.428380 | 1.560823 | 1.981586 | 2.923039 |
| weighted16-paired | 574732 | 85312 | 1.398616 | 1.379933 | 1.404748 | 1.631546 | 2.236284 |

| Prices | Scope | Pure optima | Pure | Mixed | Held pure | Held mixed | Held tie range |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [1,16] | common | union-paired | 1.464880 | 1.464880 | 1.464880 | 1.464880 | — |
| [1,16] | independent | union-paired | 1.466313 | 1.466313 | 1.466313 | 1.466313 | — |
| [1,16] | arbitrary | union-paired, weighted4-paired, weighted16-paired | 2 | 2 | 3.561330 | 3.561330 | 2–3.561330 |
| [0,∞) | common | union-paired | 1.861543 | 1.861543 | 1.861543 | 1.861543 | — |
| [0,∞) | independent | union-paired | 2 | 2 | 2 | 2 | — |
| [0,∞) | arbitrary | union-paired | 2 | 2 | 2 | 2 | 2–2.959880 |

### meeting (costs-crj467-price1-ids, costs-crj467-price1-http)

Excluded IDs — —

| Arm | E | U | E/OPT | p=1 | p=4 | p=16 | U/OPT |
| --- | --- | --- | --- | --- | --- | --- | --- |
| memo-meeting | 666578 | 217989 | 1.627416 | 1.853824 | 2.363928 | 3.494433 | 5.714147 |
| union-meeting | 602923 | 70890 | 1.472005 | 1.412138 | 1.362064 | 1.461197 | 1.858240 |
| weighted1-meeting | 601519 | 156365 | 1.468577 | 1.588329 | 1.885230 | 2.610359 | 4.098797 |
| weighted4-meeting | 569530 | 111341 | 1.390478 | 1.426930 | 1.559365 | 1.977508 | 2.918582 |
| weighted16-meeting | 572040 | 85111 | 1.396606 | 1.377219 | 1.402014 | 1.626610 | 2.231015 |

| Prices | Scope | Pure optima | Pure | Mixed | Held pure | Held mixed | Held tie range |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [1,16] | common | union-meeting | 1.461197 | 1.461197 | 1.461197 | 1.461197 | — |
| [1,16] | independent | union-meeting | 1.463106 | 1.463106 | 1.463106 | 1.463106 | — |
| [1,16] | arbitrary | union-meeting, weighted4-meeting, weighted16-meeting | 2 | 2 | 3.558897 | 3.558897 | 2–3.558897 |
| [0,∞) | common | union-meeting | 1.858240 | 1.858240 | 1.858240 | 1.858240 | — |
| [0,∞) | independent | union-meeting | 2 | 2 | 2 | 2 | — |
| [0,∞) | arbitrary | union-meeting | 2 | 2 | 2 | 2 | 2–2.955694 |
