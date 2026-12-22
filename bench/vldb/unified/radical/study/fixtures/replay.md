# Memory admission and ordered verification for native reverse images

This companion accepts only the ordinary unstrided, unfolded reverse
images made by the paired builders. Its inputs must stay private and
immutable. The estimate assumes a successful build with the declared
ordinary star cap. It is a planning check for known products. It cannot
authenticate files or protect against adversarial count fields.

```text
Before
  reverse image → full checked open → trusted SPO replay

After
  image signature + 13 column headers → workspace estimates → admit or defer
  admitted image → independent checked open per stream
        ├→ smaller SPO sweep   ↔ ordered [S,P,O]
        ├→ literal POS replay  ↔ ordered [P,O,S]
        └→ reverse OP replay   ↔ ordered [O,P,S]
```

## Predeclared decision

On a 64-bit build with 24 GiB address space, an example policy reserves
1 GiB for overhead, allows 23 GiB of planned vectors and limits the SPO
sweep to 6 GiB. Use a separate verifier process for each feed. Charge
the producers, admission reads, independent opens, scan and comparison
to the validation campaign. The Rust read comparator can consume either
canonical triples sorted by the named permutation, or physical ordered
tuples. Consecutive duplicates in the feed are legal. The decoder must
deliver a strictly increasing stream. Every position must agree and the
two distinct streams must end together.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  study/replay.rs -o "$OUT/replay"
"$OUT/replay" gate "$IMAGE" 65536 24696061952 6442450944
"$OUT/replay" spo "$IMAGE" 65536 24696061952 6442450944 input.spo
"$OUT/replay" pos "$IMAGE" 65536 24696061952 6442450944 input.pos-spo
"$OUT/replay" ops "$IMAGE" 65536 24696061952 6442450944 input.ops-spo
```

For native [P,O,S] and [O,P,S] feeds use `native-pos` and `native-ops`
respectively. A final `-` reads stdin. The `gate` invocation reports
`allow_spo`, `allow_pos`, `allow_ops`. A zero means defer that replay.
Successful probing by itself supplies no validation. Each actual replay
rechecks the headers and refuses if its direction is inadmissible.
Require `verified=1`, zero process status and every upstream producer
to succeed. Preserve refusals, disagreement and partial attempts.
A sorted POS build and successful POS check alone cannot disprove an
inconsistent, independently supplied SPO view. Always include the
trusted SPO comparison for a successful migration claim.

### Fixed outer bounds

For at most 1,253,567,798 rows, 92,498,623 subjects, 8,604 predicates
and b=65,536, the [native inventory](census.md#native-pair-inventory)
gives these simultaneous ceilings, in bytes. No observed census enters
this policy.

| Phase | Extra requested vector bytes beyond the image |
|---|---:|
| Streamed cycle walk | 156,695,976 |
| Interval link validation | 5,065,138,112 |
| Ready order proof | 391,739,940 |
| Smaller SPO sweep | 5,384,265,684 |

Thus an image of at most **19,311,796,268 bytes** passes all four
under this inventory. POS and OPS need only the opening phases, so
their standalone sufficient threshold is **19,630,923,840 bytes**.
A larger image can also fit if the exact dimensions below certify
the smaller footprint. The wire builder's worst-case 42,375,408,557
bytes do not guarantee a subsequent in-memory open.

### Finer fixed rule on the finished image

The preflight reads exactly 237 framing bytes from the image and
skips payload words by seek. It checks the reverse signatures, count
relationships, column widths, endpoints and file size B. It obtains
the subject count S, triple count N, token count C, head count H,
label count D and marks directory length W=ceil(C/64). All admission
numbers are in bytes. The following extra arrays occur in separate
phases.

1. The streamed decoder retains packed data and walks the cycle map
   with an 8W-byte bitmap. The ready proof takes zero extra vector
   bytes if C=H, 8W if D=C otherwise, and 20W in the remaining case.
2. When intervals are explicit, rebuilding for equality uses 8H raw
   bytes plus the larger of the packed link buffer and a laminar stack
   with its last growth overlap. Link values are bounded by max(S,H)−1.
   The stack stores 16-byte pairs and budgets 24 times the rounded
   capacity. A nested chain of z different intervals has z different
   positive lengths, hence z(z+1)/2 ≤ N for a valid image. Use the
   largest such z up to min(S,H), rounded to a power of two with minimum
   four. Implicit singleton intervals take no such arrays.
3. The SPO sweep takes the smaller of 4C and
   8D + 4 ceil(C/4096) + 4 min(C,4096) bytes for routing.
   Write k=min(D,N−C). When 4S < 16k and 4S fits the sweep limit, a
   separate 4S-byte difference pass bounds actual carry before the
   routing table is allocated. No long interval covers a giant, so
   a successful builder with cap b needs at most 16 min(b,k) carry
   bytes. Otherwise charge 16k. Enforce this computed ceiling directly
   at the scanner, retaining its independent refusal and completion
   checks. A cap mismatch can cause rejection.
4. POS and OPS iterate each ordered label and its single direct
   posting range, then expand each subject interval in ascending order.
   The reverse permutation orders OPS labels. A nonzero buffered or
   sorted work count on this route is a failure. The general star
   reordering and receiver-merge routes are excluded.

Admit if B plus the maximum needed extra space fits the vector
allowance, and the relevant sweep fits its own cap. The image length
includes framing, while the vector calculation excludes streams,
small I/O buffers, executable, stacks, allocator rounding and retention,
the filesystem and other processes. The 1 GiB difference is an example
headroom allowance. It cannot guarantee that an allocation succeeds.

## Independent checks

Each verification invocation streams the image through the walk-based
cycle checker and ready incidence validator. Opening checks strict POS
keys and the reversed OP sequence, owner spans and increasing postings.
The comparison then constructs ordered keys from both raw records and
decoded triples separately. Neither stream is sorted by this verifier.
It rejects decreasing input, even after a run of duplicates, and
checks for a trailing short record after the last distinct match.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
  --test study/replay.rs -o "$OUT/replay-tests"
"$OUT/replay-tests" --test-threads=1
```

The targeted tests cover all subsets of eight distinct triples with
duplicates and extreme IDs, canonical and physical feeds, malformed
framing, insufficient resources, wrong order, missing and excess records
and short reads in the last duplicate. Additional tests swap two internal
packed O entries or two OP permutation entries while keeping the lengths
and extrema fixed. The framing gate still admits both. Full validation
must reject both before comparing an external feed.
