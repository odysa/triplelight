# Alias traversal and reciprocal learning in positive-path counts

On the joint layout, combining direct delivery of posting heads with reciprocal learning beat raw counting in all ten scored blocks. On the role layout, the combined policy's smaller advantage depended on one product, citations. The two layouts implement different traversal shortcuts.

## Replay

Use Python 3.11 or newer from this directory. Replay requires only the standard library and the three local archives.

```sh
python3 -B replay.py
python3 -B -m unittest -v test_replay
python3 -B replay.py --json
python3 -B replay.py --calls
python3 -B replay.py --diagnostics
```

The first command verifies the complete capture and both original reports. The last three emit the original summary, normalized calls and separate post hoc checks. With a checkout at `f92bb503e57d415c4ddbbd2fefab7279374d3e10`, `python3 -B replay.py --source "$CHECKOUT"` also checks the relevant implementation files by digest. The public implementation at `aad9706b64ff789e2509bb44bca13ab815ff452f` has the same worker sources as the original trial. The [earlier comparison](../role-memo-01/README.md) varies the learning policy with a fixed traversal.

| Original record | SHA-256 |
| --- | --- |
| Registered plan | `3127a09de5749c195ddc96a6fca856f783b21733aa611e4c1c45b4fc57dc9705` |
| Capture inventory | `69267e9a6a668e8aeeccc05843f07f5a8038800d9905276a662d26c85109812f` |
| Normalized calls | `f0b58ab80ab38d8c6eeaf784a92d6c8b3ec0f99a189dfbefea629a5cad85fc09` |
| Registered summary | `11ec26dc5c9920c6b840b2fbb15750c24d146bdf09083ab069f93a082b23f4fe` |

`registry.json.gz` contains the plan, launch record, registered oracle, image sizes and weighted endpoint packets. Replay regenerates all 275 requests from the packets and checks their hashes. `calls.jsonl.gz` preserves the phase, process receipt and full worker output per slot. Replay restores the empty stderr entries and serializes each original JSON record with sorted keys, compact separators and one trailing newline. All three gzip timestamps are zero. The offline check relies on the registered worker and image identities.

There were **3,025 successful calls** under the capture seal, comprising 275 calibrations in block zero and 2,750 scored calls. No failures, replacements or exclusions occurred. A separate 40-call pilot in `pilot.jsonl.gz` checked eight products and reused their calibration slot numbers. It has its own release digest and contributes no timings to the estimates.

## Matched design

The five arms used one [worker](../../vldb/unified/trial/reach.rs). The raw arm uses original identifiers on the same quotient image. Four guarded arms cross two traversals and two settings for learning.

| Traversal | Learning off | Reciprocal learning |
| --- | --- | --- |
| Stream | SG | X |
| Gaps | G | GX |

[Traversal](../../vldb/unified/hybrid/reach/row/gaps.rs) differs by layout. On role images, a dead alias can trigger a probe when at least eight members remain in its interval. Only the portion below the next possible continuation can be skipped. On joint images, both roles share the representative. Delivering a posting head directly avoids opening its aliases. The [continuation check](../../vldb/unified/hybrid/reach/mod.rs) still tests activity. [Reciprocal learning](../../vldb/unified/hybrid/reach/memo.rs) retains role facts and empty alias spans during one count. The 131,072-byte limit covers retained cells only.

Each arm used the same ordered positive-path product with a bound predicate, source-major order, Meeting, positions and retirement after final use. Limits were 4,194,304 records, 1,048,576 owner keys and 524,288 mask words. The [process wrapper](../../vldb/unified/trial/resources.py) launched a fresh worker with a 420 s timeout on macOS arm64. Settings were `LC_ALL=C`, `RAYON_NUM_THREADS=1`, `TL_SUCCINCT_CUTS=span`, `TL_FIBER_GAP=bounded` and `TL_FIBER_WALK=both`. File caches could persist.

The active host was a 10-core Apple M1 Max with 64 GiB of memory. Observations before and after the run showed 19,544.62 and 19,536.62 MiB of swap in use, respectively. Memory pressure was level 1 at both boundaries. The filesystem events daemon used close to one CPU at both observations. No other orchestrated benchmark or build ran on this host. These boundary observations cannot establish conditions during each slot.

The 55 products share 39 images from the [matched count experiments](../role-clock-01/README.md). Each layout has 13 ordinary products across citations, GO-basic, 10M skew and five products on each of two YAGO views. The ten synthetic fixtures per layout and nine role controls are separate. The ten scored arm orders balance position and adjacent predecessors within a panel. Traversal of the panel list alternates direction.

## Registered results

Each panel needs all 50 scored calls with positive count times. Within a block, the analysis sums matched times and work across panels. Logical record peaks, cell bytes, mask bytes and process peak RSS use maxima. Ratios divide matched sums within each block before taking the median. Values above one favor the denominator. A zero denominator in any block gives a null ratio. The full summary retains every vector, range and strict win count for 59 populations.

The raw through GX columns show median count sums in milliseconds. They include demand preparation, search, scalar payment and any learning. They exclude image opening, reader preparation, SPARQL parsing and factor generation.

| Products | n | raw | SG | X | G | GX | raw/SG | raw/GX | SG/GX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 13 | 572.73 | 683.53 | 569.20 | 680.75 | 565.70 | 0.8390 | 1.0133 | 1.2071 |
| Ordinary joint | 13 | 562.25 | 655.99 | 558.19 | 536.02 | 515.87 | 0.8589 | 1.0986 | 1.2766 |
| Supplemental role | 10 | 51.09 | 46.53 | 46.23 | 46.48 | 46.28 | 1.0984 | 1.1047 | 1.0068 |
| Supplemental joint | 10 | 52.20 | 46.30 | 46.15 | 40.97 | 40.73 | 1.1185 | 1.2720 | 1.1372 |

Ordinary raw/GX ranged from 0.9991 to 1.0245 on role and 1.0723 to 1.1189 on joint. GX won nine and ten blocks, respectively. With opening and reader preparation included, the medians were 1.0066 and 1.0526. Whole-process wall ratios were 1.0060 and 1.0466.

| Products | Gaps without learning SG/G | Gaps with learning X/GX | Learning on Stream SG/X | Learning on Gaps G/GX | Post hoc interaction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary role | 1.0036 | 1.0029 | 1.2004 | 1.1994 | 1.0005 |
| Ordinary joint | 1.2289 | 1.0946 | 1.1716 | 1.0454 | 1.1202 |
| Supplemental role | 0.9996 | 0.9999 | 1.0058 | 1.0075 | 0.9983 |
| Supplemental joint | 1.1300 | 1.1313 | 1.0048 | 1.0055 | 0.9994 |

The first four contrasts were registered. The final column takes the median of `(SG/G)/(X/GX)` formed inside each block. A value above one means the traversal improvement shrank when learning was enabled. On ordinary joint products this ratio ranged from 1.0863 to 1.2038. The two gains overlap. On ordinary role products the range was 0.9902 to 1.0246.

The replay verifies weighted answers and the registered search counters for every slot. The four guarded arms must agree on search and selection fields except physical work, alias reads, suppressions and peak records. Learning must preserve traversal counters. Gaps may reduce physical work without changing the search policy. These checks cover aggregate counters. They cannot certify an ordered trace.

- **Role** retained 637,228 guarded events per ordinary block. G and GX made 1,884 probes and skipped 2,235 aliases, reducing alias reads from 13,675 to 11,440. Only four ordinary products skipped any aliases.
- **Joint** retained 641,082 guarded events. G and GX delivered 597,621 posting heads directly, reducing alias reads from 4,675 to zero. X reported 481,905 empty span hits. GX needed none.
- **Learning** activated on 8 of 55 products in each of X and GX, including just citations among the ordinary products per layout. The other 47 finished before activation. None declined. Peak cell payload was 55,540 bytes.

## Post hoc sensitivity

Citations accounts for 85.3% of role and 85.4% of joint raw count time. GX beat raw on 4 of 13 individual role products and 11 of 13 joint products by median paired ratio. Removing citations gives raw/GX of 0.8800 on role (0/10 blocks) and 1.0156 on joint (9/10). Keeping one product per ordinary image, using the unsuffixed YAGO requests, gives 1.0197 and 1.0983. Removing collision from the synthetic fixtures gives 0.9383 and 1.0573. The subsets change the workload.

The registered estimates retain all timing outliers. The largest scored excess of process wall time over child user plus system CPU was 44.83 ms at slot 1515, role citations, GX, block five. Its cause is unknown. The ranges describe repeated first calls on this host.

The [first-arrival experiment](../role-first-01/README.md) tests when a running minimum can eliminate an entire repeated interval.
