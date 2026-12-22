# Binary grammar training result

All 15 registered policy cases and 45 Rust stage invocations
completed. There were no refusals or retries. All 90 complete
sorts and 90 largest-tail traversals matched. Replaying the
[ledger](check.jsonl) verifies its full denominator and charges.
This is a structural training diagnostic on a shared local host.
It provides no elapsed-time comparison, production estimate or
held-out transfer result.

* Source `f527853833ef8d13e64e7accaf87d1c3ca6c4ef7`.
* [Protocol](../../study/fixtures/separable-training.md)
  `c5d75a84a9b223185a21ad5509419c6eaf5386d7`.
* Worker SHA-256
  `f85858c9db7d0594a2238690ff8df9ffa81fd8af38bcb6e477668c044c871c28`.
* Ledger SHA-256
  `d071ab65d8c9070defbe8bd61256132f9d176cdc961875883b97ec2bfe969684`.

```sh
python3 -B study/fixtures/separable_panel.py results/separable/check.jsonl
```

```text
Control      one canonical row per tree → many pending rows
Trial        shared signed subtrees → fewer pending rows
                                        + navigation on every branch
Independent  source rows → recomposed ID streams and branch checks
```

## Image bytes and workload shape

Each row lists a fixed source. The last column is the prior
[axial universal](../axial/check.jsonl) image on the same canonical
dump. It uses a different grammar and page geometry.
The synthetic control has no prior.

| Graph | Rows | Points | Pairs | Greedy | Greedy B/row | Axial |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 284,900 | 292,767 | 290,698 | 4.066 | 291,684 |
| Citations | 352,807 | 1,118,964 | 1,118,519 | 1,101,401 | 3.122 | 1,152,441 |
| Compact | 299,694 | 2,902,029 | 2,786,840 | 2,687,676 | 8.968 | 1,292,157 |
| Expanded | 1,001,790 | 8,543,371 | 8,180,888 | 7,748,789 | 7.735 | 4,547,250 |
| Shuffled | 8,193 | 198,099 | 202,088 | 203,820 | 24.877 | — |

Greedy beats pairs on all four real graphs and beats points on
three. Against axial, two image gains and two losses remain.
Even the points image on shuffled exceeds the raw 196,632 bytes.
Greedy adds another 5,721 bytes without any run coalescing.
The following are exact greedy costs. Object deltas are a subset
of payload. Framing is three bytes per page plus sixteen.

| Graph | Payload B | Object delta B | Navigation B | Framing B | Packets | Pages |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 198,678 | 128,791 | 88,650 | 3,370 | 18,818 | 1,118 |
| Citations | 784,749 | 633,474 | 300,097 | 16,555 | 20,342 | 5,513 |
| Compact | 2,300,285 | 1,887,774 | 373,326 | 14,065 | 45,874 | 4,683 |
| Expanded | 6,841,764 | 6,199,979 | 860,050 | 46,975 | 56,058 | 15,653 |
| Shuffled | 192,536 | 65,536 | 10,881 | 403 | 2,446 | 129 |

On both YAGO views the binary grammar's object deltas alone
exceed the entire prior image. Compact and expanded respectively
coalesce just 15,580 and 15,570 object IDs. Their average object
delta including padding costs 6.64 and 6.29 bytes per remaining
run. Any fix confined to branch orientation leaves both losses.

## Collapsed branch labels

Logical drops count internal nodes whose entire role traversal
is identity, including omitted monotone subtrees. S drops equal
the full internal count. Joint drops require both P and O to
be identity. Costs include sparse masks separately from the
stored commands. Each command charges two sign bits, six split
bits and no separate padding. Logical savings below must not
be summed into physical savings.

| Graph | S drops | P drops | O drops | Joint drops | Stored slots | Sign bits | Occupancy B |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 52,678 | 45,099 | 20,960 | 17,542 | 35,522 | 71,044 | 8,408 |
| Citations | 332,465 | 332,465 | 293,749 | 293,749 | 38,721 | 77,442 | 42,792 |
| Compact | 253,820 | 246,825 | 106,041 | 104,974 | 149,142 | 298,284 | 36,992 |
| Expanded | 945,732 | 939,508 | 781,370 | 780,368 | 165,722 | 331,444 | 103,856 |
| Shuffled | 5,747 | 1,810 | 1,803 | 743 | 5,609 | 11,218 | 112 |

Across the five greedy trials, 287 pages additionally passed
recursive split checks on every internal packet boundary in the
page. Independent packing, extrema and command checks covered
all pages in all arms.

## Work and limitations

Each cell below sums nominal read bytes over all six orders. The
prescribed probes include one longest-tail count, three seeks,
three membership counts and one self-intersection per order.
The binary grammar directly merges tail IDs. The axial control
uses the shared materializing intersection. Any advantage on
these combined probes cannot be attributed solely to the layout.

| Graph | Full greedy | Full axial | Tails greedy | Tails axial | Probes greedy | Probes axial |
|---|---:|---:|---:|---:|---:|---:|
| Ontology | 3,445,962 | 8,603,640 | 454,753 | 811,426 | 1,433,844 | 2,455,692 |
| Citations | 14,215,152 | 40,734,474 | 1,493,844 | 2,808,154 | 4,507,728 | 8,424,312 |
| Compact | 26,564,304 | 36,482,190 | 3,819,270 | 1,220,663 | 11,045,111 | 3,670,902 |
| Expanded | 73,849,848 | 123,315,216 | 6,589,499 | 1,647,305 | 18,507,435 | 4,943,514 |
| Shuffled | 1,334,796 | — | 26,222 | — | 119,718 | — |

Full output reads drop versus prior axial in all 24 matched
orders. They rise versus both points and pairs on all five
graphs in aggregate. Among tails and probes, SPO, SOP, PSO and
OSP read less than axial but POS and OPS read more on each
matched graph. Exactly these last two fix P,O and lack the
subject fence. In expanded the POS and OPS tail penalties are
2,711,106 and 3,837,390 bytes respectively. All new tail
traversals and probes sort and buffer zero rows. For a full
six-order sweep each arm of the new representation queues 5N
rows and caches five headers per page. This does not capture
the peak number live, comparison cost or the operations on
temporary buffers.

The 18 limit checks per graph illustrate the risk of pending
heads. All output counts here are sums for the 18 checks.
Construction, opening and full checker are separate process
peaks in bytes for greedy. The full checker owns independently
sorted input and reserialization buffers. It is not the memory
required by a single visit.

| Graph | Sent | Points decodes | Pairs decodes | Greedy decodes | Build RSS | Open RSS | Check RSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 114 | 606,503 | 329,602 | 175,748 | 2,195,456 | 2,572,288 | 7,749,632 |
| Citations | 126 | 2,778,591 | 1,402,551 | 174,601 | 2,277,376 | 4,227,072 | 17,760,256 |
| Compact | 126 | 2,700,240 | 1,402,237 | 462,857 | 2,326,528 | 7,421,952 | 23,920,640 |
| Expanded | 114 | 8,613,648 | 4,384,259 | 486,893 | 2,441,216 | 17,498,112 | 58,130,432 |
| Shuffled | 90 | 66,590 | 37,170 | 23,032 | 2,179,072 | 2,424,832 | 2,916,352 |

All real greedy builds have lower process peaks than their
historical in-memory builds. The writer, buffering, process
lifecycle and input ownership also changed. Opening is smaller
on ontology and citations, larger on compact and expanded.
The comparisons motivate separate experiments on wide role
IDs and heap initialization. They do not establish competitive
time or a general benefit from greedy segmentation.
