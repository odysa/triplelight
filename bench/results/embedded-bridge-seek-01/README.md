# Can the compressed weight stream replace a structural join?

Two embedded Rust experiments reuse the [ten guarded chains](../embedded-bridge-transfer-01/)
on 1,253,567,798 Wikidata triples. All ten were already known during
design. The same two complete positive streams are resident throughout
each experiment. No residual-only stream can drive these rewrites.

## Removing one input

For a subject s let w(s) sum the right predicate's out-degree over the
bridge neighbors of s. A complete stream stores (s,w(s)) whenever
w(s)>0. The fixed guard has multiplicity zero or one per subject.
Enumerating just the guard in subject order and looking up w(s) therefore
produces exactly the positive grouped counts, even for an empty result.
This argument requires the independent variables and fixed guard of
these queries. A residual against structural degree needs that degree
to recover a missing weight.

Each of three passes rotated all three methods through every position.
The [90 executions](direct.tsv) used identical inputs and executable.
Times include IRI decoding. The pilot times two private 4,096-group
prefixes on ambiguous cases, then starts the selected traversal again.

| Driver | Total s | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| Guard only, look up weights | 38.901 | 481.99 | 4,418.53 | 4,418.78 |
| Pilot, original intersection or probe | 22.722 | 531.20 | 1,977.58 | 2,110.82 |
| Probe guard from every positive weight | 29.824 | 846.85 | 1,993.32 | 2,204.84 |

Removing the structural input improved the pooled median but hurt both
chains with P21/Q6581097. On P19/P625 the median reached 4,122 ms against
1,396 ms for the pilot. Conversely, P19/P625 with P103/Q1860 took
35 ms against 43 ms for the pilot and 536 ms for the probe. See
[all per-pattern medians](direct.txt). With only 30 samples per mode
the nearest-rank p99 is the maximum.

### What a prefix reveals

[Replay of earlier counter logs](prefix.txt) gives the key, graph
lookups for existing and probe, rank plus select operations in the
same order, then the faster full traversal by earlier median. For
three of four sampled cases both prefix metrics favored that traversal.
For P106/P21/Q6581072 the prefix charged 213,084 bit-vector operations
to the probe versus 34,141 to the existing path, yet the probe had a
faster full median. Replacing the timer with this counter still misses
that case. These four are selected by the pilot gate.

## Skipping encoded blocks

The second experiment keeps the structural intersection and changes
only the positive cursor's directory. Every 256th record contributes
its absolute final ID and exclusive byte offset. To seek x, skip only
blocks ending strictly below x. Restart the delta decoder at the final
skipped ID and offset. If previous pops have advanced past that ID,
keep the later cursor. An exact boundary hit must remain observable.
The restart state is internal and never emits a synthetic weight.

On this 64-bit build the two directories cost 576,608 bytes, or 5.10%
on top of 11,315,758 encoded bytes. This is retained vector capacity.
It excludes stack objects, transient build capacity and the rest of
the database. Both processes use the same new cursor type. The on/off
comparison cannot measure changes in cursor size versus the prior build.

## Reproduction

Run `bash bench/results/embedded-bridge-seek-01/verify.sh` from the public
root. This replays captured logs, decisions in the prior experiment,
hash equivalence to the prior audit, the full rotation and byte counts.
It does not execute the engine. The independent HDT reference and the
two sorted decoded audits are described in [the original replay
instructions](../embedded-bridge-transfer-01/replay.md). These additional
runs check ordered ID/count digests, group counts and counts of solutions
against the audited stream. Decoder activity is checked separately.

For engine execution use the private base and dependencies described
there. Keep pages-pilot from revision 9f4b917395bde877ea2bdf999518fca8aff9405c.
Apply access.patch as before and then skip.patch from this directory's
source.zip. Build the same release example as pages-skip, revision
6a5491c30f1a34ac0e2e32995cd9fea156cf8d53. Place both binaries and the
pinned auxiliary files in a fresh directory. Set DEGREE_DIR as before.
From this fresh directory run this folder's run-engine.sh via its
absolute path with Bash. The archived launcher combines the modes for
both runs. TL_SUPPORT_SKIP=256 is opt-in. Graph tracing is off.

Both local experiments use warm filesystem state, one outstanding
request, a 60 s deadline and a 1 MiB tracked query budget per request.
Each process opens the store and builds its own supports before timing.
RSS includes those costs. These experiments exclude HTTP, cold cache,
competitors, ingestion and the original WDBench query roster.

### Results for four alternating passes

| Metric | Original cursor | Indexed cursor |
|---|---:|---:|
| 40 requests, seconds | 39.595 | 38.801 |
| Throughput, queries/s | 1.010 | 1.031 |
| Including one support build, queries/s | 0.737 | 0.748 |
| p50 / p95 / p99, ms | 539 / 3060 / 3446 | 593 / 3053 / 3223 |
| Maximum process RSS, bytes | 243,515,392 | 253,526,016 |

[All raw requests](fences.tsv) and [paired results](fences.txt) include
every case. Both P103/Q1860 patterns improved in four of four pairs.
Median latency fell from 66.959 to 43.626 ms for P106 and from 46.639
to 34.460 ms for P19. P106 with P31/Q43229 also improved in four pairs.
The empty P19 case with that guard lost all four, from 108.457 to
115.189 ms. An empty result alone does not tell us how much cursor
work ran. The process peak difference exceeds the directory payload.
There is no allocation trace here to attribute it to the directory.
A 2% difference in cumulative time on a warm local machine with this
dispersion is weak evidence for a general benefit. Keep this opt-in.

Both experiments completed all 170 requests combined with matching
ordered digests and zero reported query spill. Decoded output was not
independently re-sorted for each timed request.

## Transfer to the original workload

The [shape census](coverage.txt) finds **zero direct aggregate queries**
in the original 2,658 SELECT * requests. It checks the pinned five files
for GROUP BY and COUNT. The following syntactic counts concern only
the 681 multiple_bgps requests. They overlap and are not execution hits.

| Fixed-predicate motif | Whole BGP | Contained, including whole |
|---|---:|---:|
| Two outgoing edges from one subject to distinct variables | 21 | 134 |
| Outgoing two-edge chain | 7 | 65 |
| Chain plus fixed outgoing guard at its start | 10 | 26 |
| Guarded chain using one of the two stored predicate pairs | 2 | 7 |

All three variable roles are distinct. A guard has an IRI object.
A contained motif can have other constraints on its variables. Only
multiple_bgps/151 and /435 match the exact guarded shape with these
pairs. Even on those two, substituting a count loses projected bindings.
For SELECT * an exact zero can prune a center, but every surviving
bridge and leaf binding must still be enumerated with its multiplicity.
No speedup for the original workload follows from the grouped results.

To reproduce with the [private pinned source](../../vldb/wdbench/README.md),
run from this directory with its source root containing Queries/.

~~~sh
python3 -B coverage.py "$src" | diff -u coverage.txt -
~~~

The script checks the source hashes through prepare.py and rejects any
unparsed multiple-BGP input. Public CI does not download the workload.
