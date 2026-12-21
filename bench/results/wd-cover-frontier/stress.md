# Synthetic phase controls with actual native reads

[Directory model](../../../docs/pos-call-cover.md) ·
[WDBench control](README.md) · [Full synthetic receipt](stress.json.gz)

The WDBench saving is small. These generated cases ask when a mixed
read could pay, and when the extra directory eliminates that gain.
The generator and prices were fixed locally before the first scan.
The cases are intentionally constructed, with no held-out claim.

## Design

Each graph contains one triple for each of 53,248 subjects. A single
fixed predicate and object select 6,144 subjects in 24 clusters.
The gaps contain 2,048 distractors each. The six graphs have the same
dictionary, triple count and answer count. A shift controls how many
distractors sort before the selected object in OSP. POS starts with
the selected predicate. The native frame size is 256 rows. The
encoded subject range differs if a frame straddles a gap.

| Name | OSP shift | Target cluster sizes in one-based order |
|---|---:|---|
| aligned | 256 | 256 throughout |
| pos | 128 | 256 throughout |
| osp | 128 | 128 first, 384 last, otherwise 256 |
| switch | 128 | 384 at 12, 128 last, otherwise 256 |
| return | 128 | 128 first, 384 at 12, otherwise 256 |
| alternating | 128 | 128 and 384 repeated twelve times |

Build both V5 and V6 independent-order stores for every graph. Price
payload calls at 0, 64 or 256 byte equivalents with either the normal
262,144 byte cap or a deliberately small 1,024 byte cap. Use four
plans at every combination.

- **POS** opens only POS and buys the complete candidate range.
- **OSP** opens only OSP and filters its complete candidate range.
- **Cheapest** opens both and buys the cheaper of those payload plans,
  resolving equal prices toward POS.
- **Cover** opens both and optimizes the conservative overlap cover.
  Subjects from selected POS frames take precedence over any second
  copy from OSP.

All four plans filter the same `SELECT ?s WHERE { ?s <urn:p:m> <urn:o:m> }`
atom. For each call a standalone Python reader issues exactly one
`os.pread` and accepts only a complete response. It checks every
frame's CRC, width, ordering and last key, then reconstructs the
selected ID bag. For this generated IRI-only data the check compares
against both the sorted target IDs and the typed SPARQL multiset from
the generator. It excludes materialization and term decoding from
the charged read model.

## What is charged

- `warm` counts the actual payload request lengths plus the fixed price
  times their number, assuming resident directories and resolved keys.
- `role_open` adds the bytes and prices of two explicit reads per opened
  order, one header and the complete directory with checksum. There
  are 208 frames per order, giving `24 + 36 × 208 + 32 = 7,544` bytes.
- `with_open` also adds five reads shared by all choices, covering
  the manifest, dictionary header, footer, directory and first term
  block holding the two constants. The cap applies to payload reads
  only. This models opening just the required orders.
- `role_touched` reports distinct 36-byte directory entries examined
  for locating and covering the candidate spans, plus one eight-byte
  offset per payload request. These logical metadata accesses are
  separate from the opening charge. The loader also prepares its
  offset arrays and validates all directory entries.

Every plan issues its payload and explicit metadata requests, even
when scoring them separately. The receipt records ordered request
offsets, lengths and response hashes, the masks, candidate widths,
last-key thresholds and exact metadata sizes. The physical verifier
uses prevalidated mappings and performs extra file hashing outside
the charged reads. The work measures requested bytes and calls under
specified metadata residency. It does not measure physical disk I/O,
OS cache state, HTTP or embedded latency, CPU cost or complete
production startup.

## Outcomes

All **288 scans** matched the 6,144-row bag. They issued 1,051 payload
calls and 2,304 metadata calls. The cover plans suppressed 2,944
copies read in both orders. The generator and output agree on all
1,769,472 result rows across plans. Each of 72 cover scores matches
its own dual bound and an independent enumeration of the legal calls.

At a 262,144-byte cap and price 64 the following units include
payload and the price per call. The last column includes all opening
reads. It gives the **extra** cost of the cover against directly
opening just the better single role. This comparator is an oracle
when the better role is unknown.

| Version | Shape | POS | OSP | Cover | Resident saving | Extra with opening |
|---|---|---:|---:|---:|---:|---:|
| V5 | aligned | 7,139 | 7,139 | 7,139 | 0 | 7,672 |
| V5 | pos | 7,203 | 10,499 | 7,203 | 0 | 7,672 |
| V5 | osp | 10,147 | 7,523 | 7,523 | 0 | 7,672 |
| V5 | switch | 8,739 | 8,963 | 7,523 | 1,216 | 6,456 |
| V5 | return | 8,611 | 9,059 | 7,614 | 997 | 6,675 |
| V5 | alternating | 8,739 | 8,931 | 8,739 | 0 | 7,672 |
| V6 | aligned | 1,564 | 1,564 | 1,564 | 0 | 7,672 |
| V6 | pos | 1,574 | 1,873 | 1,574 | 0 | 7,672 |
| V6 | osp | 1,781 | 1,666 | 1,666 | 0 | 7,672 |
| V6 | switch | 1,682 | 1,765 | 1,679 | 3 | 7,669 |
| V6 | return | 1,673 | 1,774 | 1,673 | 0 | 7,672 |
| V6 | alternating | 1,682 | 1,765 | 1,682 | 0 | 7,672 |

**Adaptive coding removes most of the opportunity.** On V5 switch,
a direct POS scan reads 8,675 bytes in one call. The cover reads
12 POS and 13 OSP frames, 7,395 bytes in two calls. Suppressing
128 duplicate rows gives an identical bag. After paying for one
extra call it saves 13.91%. On V6 the two choices read 1,618 and
1,551 bytes respectively. The gross saving falls to 67 and the net
saving to three units or 0.18%. V6 with ordinary POS is much cheaper
than even the best mixed V5 choice here. The complete switch store
also falls from 517,924 to 373,075 bytes across all files.

Over all six shapes, two caps and three prices, the cover strictly
improves the resident price in 12 of 36 V5 cells and 9 of 36 V6
cells. All others tie. The aligned and alternating cases never
improve. The largest relative V5 saving is 15.59% on switch with
the small cap and price 256, where nine calls replace eleven.
The largest V6 saving is 4.14% on switch with zero call price.
At the normal cap, pricing each call at 256 eliminates all V6 wins.

**Opening both orders loses in all 72 cells** against directly
opening the better single role. Common key resolution costs 16,812
bytes and five calls per cold plan. The extra role costs a further
7,544 bytes and two calls. A comparison that already opens both
orders to choose the cheaper one pays the same metadata charge as
the cover. If directories are opened once and payloads are charged
in full for every request, the switch case at price 64 needs seven
equally profitable requests on V5 or 2,558 on V6 just to recover
the extra role opening. These thresholds omit mask planning, row
ownership and any payload reuse. They are illustrations of the
price model, with no measured workload frequency.

The [initial replay](stress-rounding.json.gz) used the
[first reservation rule](README.md#a-preserved-allocation-failure).
The corrected replay changed only `reserved` in 48 of the 72 plans.
Inputs, files, masks, calls, answers and all prices are unchanged.
For sizing, the two complete shared-host diagnostics took 8.67 and
11.11 seconds at 76,660,736 and 76,611,584 bytes of maximum resident
memory under `/usr/bin/time -l`. These totals include generation,
building twelve stores, opening, scheduling, auditing and typed
verification. They cannot be interpreted as execution-only costs.

## Reproduction

The synthetic panel needs no external graph. The original CLI is a
release build from `6970eab1b94a4c56be38da709698a2d6f0930c3f` on
Darwin arm64, Rust 1.100.0. Each invocation of `build-disk` uses
`--build-external --parallel-load=1 --build-memory-mb=256` with
`RAYON_NUM_THREADS=1`, a fresh temporary directory and only
`TL_ADAPTIVE=all` for V6. Python 3.14.5 drove the scans. Run from
the repository root with `WORK` set to an unused absolute path.

```sh
set -eu
w=bench/vldb/wdbench
e=bench/results/wd-cover-frontier
rev=6970eab1b94a4c56be38da709698a2d6f0930c3f
shasum -a 256 -c "$e/SHA256SUMS"
shasum -a 256 -c "$e/STRESS-SHA256SUMS"
python3 -B -m unittest discover -s "$w" -p 'test_paired_stress.py'
mkdir "$WORK" "$WORK/bin" "$WORK/src" "$WORK/scratch"
git archive "$rev" | tar -x -C "$WORK/src"
printf '%s\n' "$rev" > "$WORK/bin/revision"
(
  cd "$WORK/src"
  CARGO_TARGET_DIR="$WORK/target" CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 \
    cargo +1.100.0 build --locked --release --features server --bin triplelight
)
cp "$WORK/target/release/triplelight" "$WORK/bin/"
python3 -B "$w/paired_stress.py" "$WORK/bin" "$WORK/scratch" > "$WORK/replay.json"
python3 -B - "$e/stress.json.gz" "$WORK/replay.json" <<'PY'
import gzip, json, sys
with gzip.open(sys.argv[1]) as f:
    expected = json.load(f)
with open(sys.argv[2]) as f:
    actual = json.load(f)
print("CLI digests", expected.pop("binary"), actual.pop("binary"))
if expected != actual:
    raise SystemExit("scan receipts differ")
PY
```

The public receipt test needs no compilation. It independently
enumerates all cap-feasible intervals and recomputes the exact
prefix prices, checks coverage and byte accounting, expands
captured calls into frame ranks and checks the synthetic inputs
and typed answer hashes. The replay additionally checks payload
digests, contents and complete output vectors.
