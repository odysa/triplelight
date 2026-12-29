# When can ordered projection skip a fallback?

**The visibility check beat group packing on large blocked queries in embedded mode. Their HTTP ranking reversed between campaigns.** Comparing only with fallback would overstate the practical benefit.

## Two studies

W expands rows before packing sort keys. F packs groups before ordering and serves as the practical control. M streams equal masks.

* **Counting** ([count-a](count-a/ratios.tsv), [count-b](count-b/ratios.tsv)) tests U/M on four large grouped queries with mixed masks. U counts matches across masks when full outer keys agree. U beat M in all eight blocks in every primary cell. F was faster than U on the full 24-query synthetic panel in every scale, API and pass of both campaigns.
* **Visible values** ([visible-a](visible-a/ratios.tsv), [visible-b](visible-b/ratios.tsv)) tests V/U on eight large blocked queries. A hidden ordering key forces U to decline. V allows that key to vary when the tied inner blocks each project to one value. The study revisits queries already observed during Counting.

Each ratio is the geometric mean of eight paired block total-time ratios. Below one favors V. The [control comparisons](comparisons.tsv) cover both scales, both studies, tails and memory.

| Large campaign | API | Pass | Blocked V/U | Blocked V/F | All 24 V/F | Cargo V/F |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| visible-a | Embedded | First | 0.05529 | 0.93497 | 0.94870 | 1.00650 |
| visible-a | Embedded | Repeat | 0.05220 | 0.91370 | 0.93631 | 0.98212 |
| visible-a | HTTP | First | 0.22509 | 1.00405 | 0.99257 | 1.10783 |
| visible-a | HTTP | Repeat | 0.23653 | 1.04004 | 1.01691 | 0.97147 |
| visible-b | Embedded | First | 0.05419 | 0.92204 | 0.94203 | 0.95159 |
| visible-b | Embedded | Repeat | 0.05251 | 0.92184 | 0.92427 | 0.89158 |
| visible-b | HTTP | First | 0.22588 | 0.96071 | 0.96961 | 0.85118 |
| visible-b | HTTP | Repeat | 0.22740 | 0.95249 | 0.95047 | 0.98370 |

On the large graph, whole-worker peak RSS ratios ranged from 0.44398 to 0.51766 for V/U and from 0.98818 to 1.00810 for V/F.

On small blocked queries, visible-b recorded V/F of 1.14510 on the first embedded pass. Both HTTP passes also lost to F at 1.04900 and 1.00479. These results support no default change or isolated causal claim.

## Scope and checks

All four campaigns ran on one boot with separate builds for the two studies. Another process showed high CPU use at both observed boundaries of count-a and at the end of visible-a. Background OS activity appeared in all four campaigns. Boundary observations cannot attribute individual delays.

The two generated graphs contain 1,112 and 14,184 triples. Each pass includes 24 synthetic requests and three Cargo controls. The Cargo inputs repeat across scales and remain correlated. Grouped and blocked queries return identical ordered bytes. Resolved queries preserve the result bag. The interactions divide grouped by blocked U/M in Counting and blocked by grouped V/U in Visible values. Ordering may affect other work.

Each campaign completed all 864 diagnostic and 6,912 timed calls without timeouts. Each traced gate recorded 112 M and 72 U fallbacks. V matched the predicted support and emission counts on all 216 diagnostic calls in each visible campaign. Timed calls were untraced. The visible [intent](visible-a/proof.json) retained W in the schedule text. The arm map, enrolled plan and receipts all put V in that slot.

Workers use one caller, one requested Rayon thread and a 128 MiB cache. Adjacent blocks reverse arm order. The first pass opens a fresh snapshot with no OS cache flush. The repeat reuses that worker. Embedded clocks include traversal and exclude export and destruction. HTTP covers a fresh loopback connection through the final byte. Serial throughput uses summed request times. Per-block p99 equals the maximum. Peak RSS covers both passes.

## How the checks fit together

The [answer kit](answers/README.md) regenerates both graphs and checks all 54 ordered answers against Python and saved Apache Jena 5.4.0 commitments. The [proof and verifier](theory/README.md) distinguish two guarantees. The measured visibility check works for every incidence relation on fixed keys. With a specified alternating key pattern, a second rule can inspect just the actual matches. In 25,837 small cases the latter accepted another 2,717. That count measures a correctness boundary. These four timing campaigns did not run the second rule.

The [driver](driver/README.md) includes the study patches, exact build and counterbalancing instructions. Counting used [76f65594](https://github.com/odysa/triplelight/commit/76f65594c748b46f2fdf55487949f77fc8361a87) plus the counts patch. Visible values used [91c502c8](https://github.com/odysa/triplelight/commit/91c502c8e2642c21c49e9d14afc89ba291ed8dae) plus the visible patch. Both were locked Rust 1.100.0 release builds with the server feature. The host was an Apple M1 Max with 10 logical CPUs and 64 GiB of RAM, running macOS 27.0 on arm64 and Python 3.12.12. Each campaign records its binary and source commitments in `proof.json`.

## Offline replay

Run with the Python standard library. The second command optionally checks the companion answer kit and expands one campaign into a new directory.

```sh
python3.12 -IBS -Werror replay.py --self-test
python3.12 -IBS -Werror replay.py --campaign visible-b --answers answers --output expanded
```

[The catalogue](campaigns.json) binds each packet to its original summary values and five archived table hashes. Replay checks response commitments, traces, assignments and tables. `workers.jsonl.gz` commits to consecutive groups of 54 records in `calls.jsonl.gz`. `decisions.tsv` includes ties and `losses.tsv.gz` retains every slowdown across six contrasts. Raw bodies and process logs are excluded. These checks cannot authenticate the collector or reconstruct machine load. See the companion `answers/` and `driver/` folders for independent answer generation and new experiments.
