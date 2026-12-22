# Measured cost of selecting reversible gaps

The [preregistered program](../../study/fixtures/place-points.md) at
`a44ff4d4387f9a0b9191049f4f052eac67ea2a34` completed all 120 stages
on 2026-12-22 between 02:53:03 and 02:53:04 UTC. The
[12 constructed](place-structured.jsonl) and [eight fresh](place-fresh.jsonl)
inputs each had one canonical build and five separate private workers.
All 747,820 logical mapping requests, including repeats across modes,
matched their supplied targets in sequence. All 100 restored streams
matched the original serialized bytes. There were no retries or
omissions. Both lean and metered smoke checks and 192 Rust tests
passed. No real graph or previous transfer was used to fit a rule.
These are nominal work and space observations on synthetic inputs.

## Main result

**The closure is exact and often too expensive.** The [independent
oracle](../../study/fixtures/place_oracle.py) agreed on all prices and
the least optimal number of groups and dirty lines. On the eight
fresh inputs, the optimized assignment never paid for planning on
a single interval compared to the cheaper uniform mode. This is an
oracle baseline with no planning debit. Counting service only, the
tagged optimum beat that baseline once in eight. The single win saved
2,256 bytes. Planning cost 181,528 packed bytes plus 205,861 vector
bytes. The registered strict crossover is 172 reuses of the identical
plan with both movements independently paid each time. Reuse was
not executed.

In the table positive net debit is a loss. The best choice omits the
planner cost when selecting, since the controller pays it in any
case. It includes both moves, their dirty-line charges, the slot
probes and the selector. Common trace input, opening and the final
byte validation are separate. The [complete table](place-fresh.txt)
reports these arms, arc traversal, access traffic and memory.

| Fresh rows | Probes | Cheaper uniform | Exact tagged | Best | Planner | Net debit |
|---:|---:|---:|---:|---|---:|---:|
| 17 | 34 | 2,648 | 4,976 | Posting | 2,995 | 2,995 |
| 63 | 63 | 13,712 | 15,200 | Subject | 8,579 | 8,579 |
| 65 | 715 | 137,984 | 150,184 | Posting | 11,400 | 11,400 |
| 257 | 5,911 | 968,152 | 1,015,536 | Subject | 50,253 | 50,253 |
| 509 | 1,018 | 253,624 | 353,616 | Posting | 132,552 | 132,552 |
| 1,025 | 1,023 | 281,744 | 307,096 | Subject | 190,985 | 190,985 |
| 2,047 | 22,517 | 5,186,896 | 5,184,640 | Tagged | 387,389 | 385,133 |
| 4,093 | 94,139 | 13,536,704 | 14,265,752 | Subject | 816,200 | 816,200 |

Three exact tagged charges were lower than testing groups individually,
by 2,272, 1,400 and 3,280 bytes on 509, 1,025 and 4,093 rows.
Uniform modes were cheaper on all three. The 2,047-row optimum selected
55 groups, all independently profitable. Thus the only fresh tagged
win owes nothing to shared charges. Planner and trace vectors on the
largest input used 777,580 bytes compared with a 13,521-byte image.
The largest observed worker peak was 2,424,832 bytes and the driver
peaked separately at 32,325,632 bytes.

## Constructed controls

The [complete controls](place-structured.txt) include idle, empty,
one-slot and one-request inputs. The isolated query costs 64 bytes
in Posting. Planning costs 278,944 bytes despite zero gain. The empty
case ties. Three of twelve inputs, representing **two distinct
profiles**, still improve after including planning.

* Two three-cycles share a single dirty line in `joint`. Each has a
  private gain of 80 and independently rejects a 144-byte charge.
  Joint activation saves 16 in the tagged objective. The optimum
  remains worse than Posting by 1,192 bytes before planning. An
  exact tie in `tie` selects zero groups.
* `interleaved` combines those weak groups with strongly directional
  groups on other lines. The optimum switches six groups instead of
  four, improving over independent selection by the same 16 bytes.
  Three searches visit 21 residual arcs. Total service is 232,512,
  comprising 197,088 probe bytes, 576 selector bytes and 34,848 bytes
  of movement and invalidation charges. The planner adds 263,749.
  The net saving against Posting is 618,811. Reversing all requests
  reproduces the charges exactly. This model omits cache-order effects.
* `staggered` chooses eight groups. Its service saves 715,328
  against Posting and planning costs 45,008. Every selected group
  was independently profitable. The exact solver performs no search.

These accounting results do not demonstrate lower physical transfer
time, cache misses, production throughput or end-to-end SPARQL
improvement. They expose the cost of scanning cold groups and
reserving an entire residual network before knowing its size.

```sh
for arm in structured fresh
do
    python3 -B study/fixtures/place_points.py "results/staircase/place-$arm.jsonl" |
        cmp - "results/staircase/place-$arm.txt"
done
```

The metered worker SHA-256 was
`00dee5685612843ee86e81ce1805746cc42d1f78f52f7714fb929d36b01189f2`.
The constructed and fresh ledger hashes are
`87658319e76984cdddaf9368269c7349f8fe1b0275b3a7c20b396ee58a73e30d`
and `03a5a198ddd7619bd71296f452ef133fed7ae27f44a7d249626678c217622d65`.
