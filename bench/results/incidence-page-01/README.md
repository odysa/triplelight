# Charging whole-list joins for the blocks they fetch

All seven trace arms and both timing rounds matched the companion controls for 8,604 predicates. The page plan requested **2,167,832,576 bytes** for its F/V block bank. The planned mixed rule used 2,437,353,472, the same rule without page planning used 2,315,698,176 and the original executable used 2,304,839,392.

The page arm read more posting entries than mixed in 349 frames. Versus direct it requested more bytes in 431 frames. Versus the original it requested more in 3,046.

## Trace totals

| Arm | Entries | Requested bytes | Planner bytes | Peak RSS in bytes |
|---|---:|---:|---:|---:|
| raw | 445,625,548 | 2,304,839,392 | 0 | 105,152,512 |
| direct | 445,625,548 | 2,315,698,176 | 0 | 132,333,568 |
| page | 587,495,878 | 2,167,832,576 | 143,167,488 | 154,124,288 |
| rank | 587,495,878 | 2,167,832,576 | 143,167,488 | 157,679,616 |
| mixed | 445,625,548 | 2,437,353,472 | 143,167,488 | 142,426,112 |
| local | 445,625,548 | 2,437,353,472 | 143,167,488 | 152,567,808 |
| uniform | 445,625,548 | 2,437,353,472 | 143,167,488 | 145,408,000 |

The bank reads file-aligned 4 KiB windows, clips the final one at EOF and counts each window once per predicate. Metadata bytes are included in requested bytes. Metadata and execution reused 50,745,344 bytes. Forward and inverse lists shared 0 selected windows. The original executable uses smaller region-relative reads at boundaries. Headers and S/E margin traffic are excluded from these F/V bytes. Worker wall clocks include them. These are application requests. Physical disk I/O was not measured.

## Where the optimization applies

| Free pieces | Frames | Page bytes | Mixed bytes | Fewer than mixed | Fewer than rank |
|---|---:|---:|---:|---:|---:|
| none | 4,987 | 0 | 0 | 0 | 0 |
| one | 3,617 | 2,167,832,576 | 2,437,353,472 | 360 | 0 |
| multiple | 0 | 0 | 0 | 0 | 0 |
| all | 8,604 | 2,167,832,576 | 2,437,353,472 | 360 | 0 |

Free pieces here have positive cost under the best local single orientation. With one such piece the page arm prices every registered canonical class omission and strict-drop unit-slack corner for the observed page layout. With several it varies just the largest such piece, holding the others at local, and includes the uniform and mixed alternatives. A global optimum across pieces is unproved. Data-dependent widths, incidental fragments, alternative encodings and adaptive plans further limit the scope of optimality. No optimal running-time claim follows.

Choices include 8,244 uniform, 0 local, 0 mixed, 168 row, 192 column, 0 high, 0 low.

## Separate timing rounds

| Position | Worker ms | Measured phases ms | Setup ms | CPU ms | Peak RSS in bytes |
|---|---:|---:|---:|---:|---:|
| 00-raw | 41496.350 | 41400.964 | 46.686 | 34247.300 | 109,363,200 |
| 01-page | 39645.938 | 39517.422 | 4760.005 | 35338.152 | 158,285,824 |
| 02-mixed | 45053.539 | 44953.229 | 4791.318 | 40891.641 | 161,021,952 |
| 03-direct | 43921.262 | 43810.116 | 54.701 | 38338.266 | 125,075,456 |
| 04-direct | 39600.861 | 39521.879 | 51.733 | 36365.233 | 122,880,000 |
| 05-mixed | 47449.789 | 47348.005 | 4602.911 | 41263.231 | 135,610,368 |
| 06-page | 40139.508 | 40013.530 | 4645.620 | 35601.006 | 152,780,800 |
| 07-raw | 38661.522 | 38546.469 | 46.537 | 33823.580 | 105,054,208 |

Times are from isolated worker processes in forward then reverse order. Admission hashing ran separately. Polling can add about 20 ms per process. The cache state is uncontrolled. No cold-cache speedup or significance estimate is inferred. The operation is one degree-weighted count per predicate, outside a SPARQL endpoint.

## Audit and limitations

The receipt lists 0 supplied failed attempts by stage, error class and inventory. Private partial output remains with the collector. A detached receipt cannot establish that no attempt was omitted. The synthetic panel saw 4,608,000 bytes under page alignment against just 208,056 in the original. That regression motivates keeping the raw control.

The run table gives phase and resource totals. The paired table reports page minus each control, including ties and adverse signs. The source packet reconstructs every committed trace row and clock from the companion margin packet, the two compressed projections and scalar receipts. The original worker checked each forecast against actual block membership at runtime. The archived counters cannot reconstruct that membership independently.

Use the [source and replay guide](../incidence-page-source-01/README.md) with the separately authenticated [margin evidence](../incidence-margin-01/README.md).
