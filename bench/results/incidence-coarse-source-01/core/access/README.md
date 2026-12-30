# Local access to a coarse image

The reader takes only a coarse image. Use an **immutable image already checked** by the full validator and ordered reference. A point probe checks extents and selected records. It cannot validate untouched bytes, certify ordering or detect every corrupt inverse.

## Replay

Run from this directory on a Unix host with Python 3.12 or 3.14. The first command builds tiny fixtures in memory. For an existing native build, the second checks sampled positions of its miniature image against the [original edge sets](../fixtures.py).

```sh
python3.12 -IBS -Werror tests.py
F="$BUILD/tests/mini.coarse"
python3.12 -IBS -Werror fixture_access.py "$F"
python3.12 -IBS -Werror access.py "$F" 27 pso 1024
python3.12 -IBS -Werror access.py "$F" 27 pos 1024
python3.12 -IBS -Werror access.py "$F" 27 rank 0 1024
python3.12 -IBS -Werror access.py "$F" 27 select 0 5
python3.12 -IBS -Werror access.py "$F" 27 member 10 0
python3.12 -IBS -Werror access.py "$F" 27 count 0 512 1024
python3.12 -IBS -Werror access.py "$F" 27 star 0 31 512 1024 1023
```

## Why one group suffices

For object ordinal `x`, let `C(j)` count occurrences before PSO block `j`. A short posting stores sorted block numbers. Binary search gives the two local bounds. A long posting stores internal `C` values. The number of stored prefixes at most the requested rank identifies the block, skipping empty blocks. Subtracting `C(j)` gives the local rank. A POS ordinal's object and local occurrence follow from packed posting ends. Each record length follows from its degree, so one interval between sampled histogram offsets supplies the required counts.

* **F and H** store labels in PSO order. Select counts matching labels inside the chosen block. For an H point, the number of zero two-bit tags before the slot plus the preceding cold sample addresses the tail. The nonzero-tag count uses adjacent-bit OR and a masked popcount.
* **I** stores local PSO slots ordered by object within each block. Select adds the preceding group sample, counts of earlier objects in that group and the local rank. The sample for interior boundary `r` and block `j` is at `(r−1)q+j`. Forward access finds the local slot in one block, takes the last group start at or before that position and walks that group's counts. Ties skip empty groups. Slots within an object increase strictly, so binary search counts slots before an arbitrary cut.

All ordinals are zero based. Both order commands return canonical `[subject,predicate,object]` triples. `select x k` returns the PSO slot of occurrence `k` of object ordinal `x`. `rank x i` counts its occurrences in PSO slots `[0,i)`. `count o lo hi` subtracts ranks for object **ID** `o`. `member s o` locates a subject's PSO interval and checks whether this count is one.

`star o partner lo hi k` addresses an incoming star **with a fixed center**. Count outer occurrences of `o` in `[lo,hi)` and multiply by the partner degree. The quotient and remainder of `k` by that degree identify the two occurrence ranks. Two selects recover `[outer subject,o,inner subject]`. Empty or past-end ranks return the count and a null answer. This includes diagonal pairs on a self-join. Locating an unknown center across a full weighted join needs additional work.

## Charges and limits

Every command starts at the footer, binary searches the predicate directory and counts descriptor, axis, sample and residual reads. `bytes` sums successful `pread` bytes with repeats. The 4 KiB and 16 KiB ledgers deduplicate file-aligned pages across the command. `padded_bytes` charges full pages and `file_bytes` clips the last page at EOF. The accounting test intercepts reads independently. These logical observations cannot establish physical traffic or latency.

A point needs at most one residual block, one histogram group and auxiliary lookups. Forward F and hot H need only one label. For a group of `c` objects the histogram bit bound is `length(n−g+c,c(q−1))` in [wire.py](wire.py), with up to two partial bytes on slicing. The reader keeps at most 4,096 histogram record descriptors, one decoded vector of at most 1,023 values at a time and bounded byte windows. An I probe may still search 524,288 local positions and decode many small records. Repeated windows are charged again. The reader refuses individual loads above 8 MiB, total reads above 32 MiB and a 65,537th read call. Metadata calls, Python heap usage and prior validation are outside the byte ledger.
