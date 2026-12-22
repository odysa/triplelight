# PSO with one workspace bit per edge

The [registered source, proof and crossover](../../study/fixtures/sweep-pso.md)
at `9e72eeb734044aad836c45bac010a0ed5d07f145` completed all 39
requested stages on 2026-12-22 from 01:57:16 to 01:57:32 UTC. The nine
[generated](sweep-generated.jsonl) and four [training](sweep-training.jsonl)
images each had one construction and two independently validated PSO
replays. All streams matched their sorted references in full. Every
training image digest and all prior subject-merge counters matched.
There were no retries or omissions. These are shared-machine structural
results on repeated inputs.

## Training results

R and Q count nominal packed PSO bytes for the subject heap and new
sweep. T counts additional logical scratch reads and writes for the
new sweep only. Opening is identical for both arms and paid by each.
The registered strict price is the upper endpoint for nonnegative
λ satisfying Q + λT < R. This conservative model charges no subject
heap traffic. Actual addresses, comparisons and elapsed times remain
outside it. The [full table](sweep-training.txt) includes exact
fractions and heap comparisons.

| Graph | Opening B | R | Q | Q−R | T | Q+T−R | Strict λ below |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 8,934,456 | 67,796,304 | 41,748,800 | −26,047,504 | 1,264,680 | −24,782,824 | 20.596 |
| Citations | 28,329,896 | 203,780,432 | 182,220,104 | −21,560,328 | 0 | −21,560,328 | Any |
| Compact | 47,815,264 | 293,237,184 | 160,134,136 | −133,103,048 | 37,531,816 | −95,571,232 | 3.546 |
| Expanded | 193,297,392 | 692,352,720 | 571,356,992 | −120,995,728 | 95,245,672 | −25,750,056 | 1.270 |

The sweep saved 38.42%, 10.58%, 45.39% and 17.48% of packed reads
against the bounded subject heap. Against the earlier
[general point visitor](point-transfer.md), which can materialize large
groups, changes were **+159.15%, +398.40%, +56.06% and −5.33%**.
Thus three of the four per-order regressions persist. The remaining
five order results in the earlier comparison are unchanged. The
single-predicate citations case traverses local order and pays the
sampled inverse even though it needs no sorting. Ontology used five
bitmap batches. Compact used six direct lists, 99 heap batches and ten
bitmap batches. Expanded used six, 106 and four respectively.

| Graph | Original heap B | Sweep scratch B | Open and sweep vector allowance B | Original replay peak RSS B | Sweep replay peak RSS B |
|---|---:|---:|---:|---:|---:|
| Ontology | 609,424 | 8,944 | 17,084,729 | 3,375,104 | 2,752,512 |
| Citations | 400,944 | 0 | 18,000,039 | 4,866,048 | 4,407,296 |
| Compact | 2,243,280 | 37,464 | 19,397,105 | 8,126,464 | 5,996,544 |
| Expanded | 2,243,280 | 125,224 | 28,867,849 | 17,596,416 | 15,499,264 |

The peak vector allowance includes a fixed 16 MiB reserve. Process
peaks here include validation. The reference driver peaked separately
at 431,816,704 bytes including generated orders.

## Adversarial controls

The [generated table](sweep-generated.txt) preserves every case. Seven
of nine lowered packed reads, the empty case tied and one giant row
increased by 54.26%. The latter replaced a 16-byte heap with 2,032
bytes of scratch. The overall allowance was unchanged because
validation already needed that space. The empty graph allocates
neither kind of scan storage. Its plan has positive dimension floors.

At 127 labels per predicate the memory tie uses a heap. Its 2,440,912
fewer packed bytes came with 10,721,264 bytes of counted scratch traffic
and 184,960 comparisons. The strict price was 0.228. At 128 labels on
the same 16,256-row scale, 127 bitmap passes saved 1,907,296 packed
bytes and touched 907,288 scratch bytes, crossing at 2.102. These are
distinct graphs bracketing a capacity rule. They do not identify an
optimal timing threshold. The partial-word and nonaligned full-width
graphs both passed. At unit scratch price six cases improve, two lose
and the empty case ties.

```sh
for arm in generated training
do
    python3 -B study/fixtures/sweep_points.py "results/staircase/sweep-$arm.jsonl" |
        cmp - "results/staircase/sweep-$arm.txt"
done
```

The SHA-256 digests of the generated and training ledgers are
`16bf642e1966872786b0d5ffafaa53542208b71b4d03d0a78f966940a2ead900`
and `6e06fbd66e5b501946129fe509e65e5b6cd7cffbf5c5d51f3b3849044da0c9c9`.
