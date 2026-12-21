# Retirement of exhausted endpoint roles

Receipt SHA-256 `a8893e19329b8155416a3cf78bb06a8120d8ffdbcb4911ce55b2fd584df1c575`.

The same worker ran both plans across 528 attempts. All completed requests
matched the expected typed count. Timeouts remain in every denominator.

| Plan | Surface | Attempts | Correct | Timeout |
| --- | --- | --- | --- | --- |
| contact-groups | ids | 132 | 116 | 16 |
| contact-groups | http | 132 | 116 | 16 |
| contact-retire | ids | 132 | 120 | 12 |
| contact-retire | http | 132 | 120 | 12 |

Both plans completed in 232 pairs with identical event, edge and seek counts.
Groups alone completed in 0, retirement alone in 8,
and neither completed in 24.

## Paired work by case

G and R denote the immutable grouped plan and retirement. Correct counts have denominator
eight per plan. A slash separates row and column results when they differ. Dashes indicate
missing observations. OPT is the offline meeting-prefix cost. Explicit cells, explicit
negative decisions and maximum operator charge in bytes describe completed requests only.

| Case | Reader | G correct | R correct | OPT | Events | G explicit | R explicit | R negative | G peak | R peak |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| tall | control | 8 | 8 | 35 | 35 | 0 | 0 | 0 | 14656 | 14656 |
| wide | control | 8 | 8 | 35 | 35 | 0 | 0 | 0 | 14656 | 14656 |
| square | control | 8 | 8 | 254 | 254 | 0 | 0 | 0 | 88576 | 88576 |
| empty | control | 8 | 8 | 254 | 254 | 0 | 0 | 0 | 88576 | 88576 |
| mixed | control | 8 | 8 | 5 | 10 | 0 | 0 | 0 | 5536 | 5536 |
| one-row | control | 8 | 8 | 256 | 258 | 127 | 1 | 1 | 88612 / 88648 | 91148 / 91176 |
| one-cell | control | 8 | 8 | 505 | 758 | 1 | 1 | 1 | 95232 | 95296 |
| trap | control | 8 | 8 | 205 | 410 | 1 | 1 | 1 | 47076 | 48716 |
| outlier | control | 8 | 8 | 380 | 506 | 126 | 126 | 0 | 95232 | 95268 / 95296 |
| detour | control | 8 | 8 | 256 | 258 | 127 | 127 | 0 | 88612 / 88648 | 91148 / 91176 |
| long | control | 8 | 8 | 32772 | 32772 | 0 | 0 | 0 | 11276096 | 11276096 |
| billion | control | 8 | 8 | 65536 | 65536 | 0 | 0 | 0 | 22153728 | 22153728 |
| billion-row | control | 8 | 8 | 65538 | 65540 | 32768 | 1 | 1 | 23071232 | 23071232 |
| billion-cell | control | 8 | 8 | 131069 | 196604 | 1 | 1 | 1 | 23857664 | 23857664 |
| billion-cell | project-carry | 8 | 8 | 131069 | 196604 | 1 | 1 | 1 | 23880652 | 23880652 |
| billion-outlier | control | 8 | 8 | 98303 | 131070 | 32767 | 32767 | 0 | 23857664 | 23857664 |
| billion-detour | control | 8 | 8 | 65538 | 65540 | 32768 | 32768 | 0 | 23595520 | 23595520 |
| cap-row | control | 8 | 8 | 2402 | 2404 | 1200 | 1 | 1 | 928256 | 936416 / 936444 |
| cap-runs | control | 8 | 8 | 2414 | 2428 | 8400 | 7 | 7 | 928256 | 936612 / 936416 |
| billion-runs | control | 8 | 8 | 65550 | 65564 | 229376 | 7 | 7 | 23071232 | 23071232 |
| blocks | control | 8 | 8 | 1476 | 2744 / 2544 | 1344 | 80 / 74 | 80 / 74 | 82944 | 83352 |
| forest | control | 8 | 8 | 633 | 1266 | 16129 | 253 | 253 | 96252 | 98796 |
| cap-forest | control | 8 | 8 | 5998 | 11996 | 1440000 | 2399 | 2399 | 1031872 | 1055876 |
| billion-forest | control | 0 | 8 | 163838 | 327676 | — | 65535 | 65535 | — | 24644612 |
| lag | control | 8 | 8 | 508 | 762 | 16129 | 16129 | 0 | 101376 / 102396 | 101412 / 104940 |
| cap-lag | control | 8 | 8 | 4800 | 7200 | 1440000 | 1440000 | 0 | 1026560 / 1048256 | 1026560 / 1072260 |
| billion-lag | control | 0 | 0 | 131072 | — | — | — | — | — | — |
| bridge | control | 8 | 8 | 762 | 1266 | 16129 | 16129 | 0 | 106496 | 106532 |
| cap-bridge | control | 8 | 8 | 7200 | 11996 | 1440000 | 1440000 | 0 | 1042944 | 1042944 |
| billion-bridge | control | 0 | 0 | 196608 | — | — | — | — | — | — |
| private | control | 8 | 8 | 762 | 1266 | 16129 | 16129 | 0 | 109564 | 112108 |
| cap-private | control | 8 | 8 | 7200 | 11996 | 1440000 | 1440000 | 0 | 1228480 | 1252484 |
| billion-private | control | 0 | 0 | 196608 | — | — | — | — | — | — |

## Nonempty retirement records

The control reader reports physical rows and columns closed. Forward counts demanded
arrivals used to replace earlier row subtotals. Future counts deferred positives from
retired columns. Replaced counts the subset superseded by a full row. The last three
columns are distinct pair incidences before multiplying by endpoint weights.

| Case | COUNT | Rows | Columns | Forward | Future | Replaced |
| --- | --- | --- | --- | --- | --- | --- |
| one-row | 95256 | 1 / 0 | 0 / 1 | 0 | 0 | 0 |
| one-cell | 96768 | 1 | 1 | 126 | 126 | 0 |
| trap | 201 | 0 | 1 | 0 | 0 | 0 |
| billion-row | 6441959433 | 1 / 0 | 0 / 1 | 0 | 0 | 0 |
| billion-cell | 6442450938 | 1 | 1 | 32767 | 32767 | 0 |
| cap-row | 8629200 | 1 / 0 | 0 / 1 | 0 | 0 | 0 |
| cap-runs | 1431600 | 0 / 7 | 7 / 0 | 0 | 0 | 0 |
| billion-runs | 1073512448 | 0 / 7 | 7 / 0 | 0 | 0 | 0 |
| blocks | 7753 | 43 / 36 | 38 / 39 | 612 / 576 | 317 / 282 | 293 / 240 |
| forest | 0 | 127 | 127 | 0 | 0 | 0 |
| cap-forest | 0 | 1200 | 1200 | 0 | 0 | 0 |
| billion-forest | 0 | 32768 | 32768 | 0 | 0 | 0 |
