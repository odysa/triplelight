# Reading and replaying the margin evidence

The [results](README.md) concern one count per predicate in one numeric SEG snapshot. For predicate p the three atoms are `(u,p,y), (x,p,y), (x,p,v)`. A distinct central incidence (x,y) has r(x) choices for v and c(y) choices for u. The bag count is the sum of r(x)c(y) over distinct incidences. Bindings may reuse an edge. A scan of either original list orientation can compute this sum. All five workers share the same degree lookup, schedule admission and sparse reader. The comparison covers these controls for this aggregate. It cannot establish general join performance, a change in stored index size or the performance of an engine query plan.

## Reproduce

Start here with Bash, shasum and CPython 3.12 or 3.14. Set EP to the independently recorded SHA-256 of this packet's SHA256SUMS. Use an immutable workspace without links. FRESH must be a new physical absolute directory outside both packets, with an existing parent. Verification and restoration use only the two public packets.

~~~bash
set -euo pipefail
umask 077
printf '%s  SHA256SUMS\n' "$EP" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
SRC=$(cd ../incidence-margin-source-01 && pwd -P)
SOURCE_PIN=489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87
(cd "$SRC" && printf '%s  SHA256SUMS\n' "$SOURCE_PIN" | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror tests.py "$SRC"
python3.12 -IBS -Werror release.py check "$EP"
python3.14 -IBS -Werror release.py restore "$EP" "$FRESH"
~~~

Both replay commands accept an explicit physical source directory as the last argument. Restore verifies first, creates fresh lowercase hist, plan, trace and time directories, and reads back each written member. The recovered tapes reproduce the enrolled bytes, including the three EVIDENCE.sha256 manifests and PLAN summary.json. Their SHA-256 commitments are in receipts.json under stages. The outer manifest covers all files except itself. TSV compression uses gzip with a zero timestamp. Checks compare uncompressed contents, allowing differences between compressor libraries when creating another packet.

For a second implementation, follow [the original source replay](../incidence-margin-source-01/README.md#replay-historical-evidence-without-seg). Use a new destination for that procedure or reuse these recovered stages and skip its first restore. The historical reference check additionally needs the [pinned frame roster](../incidence-reversible-01/evidence/frames.tsv). It recreates both prior answer files from the ordinal controls and tests their original commitments. The source solver can also regenerate the exact policy, costs and summary from hist.tsv alone.

## Contents

| Member | Meaning |
| --- | --- |
| hist.tsv.gz | Exact positive degree histograms. Rows precede columns in each zero-based frame and each side lists decreasing degrees. |
| control.tsv.gz | Independent answer, degree moments and counts by frame. Rows correspond to subjects and columns to objects. |
| trace-*.tsv.gz | One original deterministic table per arm. The five clock columns are zero. |
| time-*.tsv.gz | Frame number and five measured clock columns for each of ten fresh processes. All other fields must reproduce the committed TRACE values. |
| receipts.json | Public commitments, input lengths and allocation receipts, admission and rehash costs, process observations and any supplied failed-attempt commitments. |
| frames.tsv.gz | Exact plan prices, per-step savings, answer bounds, fixed incidence mass, mixed list counts and corner outcomes. |
| runs.tsv.gz | Per-process worker metrics for TRACE and TIME. Position is zero based within stage. |
| pairs.tsv.gz | Every frame in both orders against all four comparators. All deltas are mixed minus the comparator. |
| losses.tsv.gz | Subset where at least one of entries, requested bytes or summed phase time increased. Individual phase regressions remain visible in pairs.tsv.gz. |
| summary.json | Original reports, derived decomposition, paired signs, cross-order phase agreement, signed CPU, wall and peak memory differences, plus counts of reversals. Quantities are integer values in their named units. |

The release contains ordinal counts, measurements, process clock readings and file commitments. It omits graph images, endpoint and term identifiers, term strings, dictionaries, native binaries, diagnostics and private paths. Frame order permits linking to the published numeric predicate roster. Exact margins and moments disclose distributional information, including rare degrees. There is no anonymity guarantee.

## Independent reconstruction

The verifier never imports the archived planner or execution gate during check or restore. Its tests optionally compare them against known small graphs. Within a frame, write r for descending row degrees and c for column degrees. The slack at rank k is

    G(k) = sum_j min(k, c_j) - sum_{i < k} r_i
    G(k+1) - G(k) = count(c_j > k) - r_k

The implementation integrates this second line over runs of constant slope. It checks nonnegative slack, dimensions and equal total mass. At a tight cut each column fills its allowed prefix to capacity. Between consecutive tight cuts s and t, only rows [s,t) and columns with s < c < t can vary. Each such row already has all columns of degree at least t. Each such column already has the first s rows. Adjacent forced spans coalesce. The plan field forced counts **row ranks** in those spans. The separate forced_entries field counts **edges** fixed by prefixes across the whole frame.

A paid list costs its entire original degree, even for neighbors already determined. Within a variable interval, omitting the degree class of largest total mass gives the cheapest one-direction policy of the admitted family. Equal masses favor the lower omitted degree. If either side is constant the interval costs zero under both restricted plans. The row_mode and col_mode columns use one class across the whole frame. The row_only and col_only columns sum the respective interval prices. Uniform chooses the cheaper sum for each frame. Local sums the cheaper price per interval.

Mixed also checks unit-slack cuts at strict drops in row degree. For k at least s+2 it can probe rows below degree r[k−1] and columns below degree k. For k at most t−2 it can probe rows above degree r[k] and columns above k. The first choice leaves a high rectangle with at most one missing edge. The second leaves a low rectangle with at most one present edge. Ties prefer row, column, high, low and then the smaller threshold pair. The [archived audit](../incidence-margin-source-01/marginaudit1262/README.md) discusses the scope of the optimization.

A check on residuals starts from full high rectangles, empty low rectangles and the omitted mass of the one-direction intervals after removing fixed neighbors. The difference of the measured residual and this provisional amount equals low-present minus high-missing. Their sum is the defect counter. This recovers both counts, subject to parity and range checks. Every arm must also satisfy

    row entries + column slots + fixed base + residual
      = edge count + duplicate variable encounters + paid fixed encounters

Full scans count every edge directly and use zero fixed base. All restricted arms must reproduce the fixed base and the number of fixed neighbors in their selected lists. The mixed plan may pay twice for an intersection. The logical decomposition telescopes from the full edge count to its price separately for every frame.

### Answer limits

For each variable rectangle, replace each row by its remaining number of edge stubs, all weighted by the **original** row degree. Do the same for columns. Pairing the two multisets in opposite sorted order minimizes their dot product. Matching order maximizes it. This follows by swapping a pair and taking the product of the two weight differences. Permitting repeated endpoints in a pair of vertices relaxes simplicity, so these bounds enclose every feasible simple graph. The verifier combines them with the exact fixed-prefix contribution and intersects with the lower bound from each sum of degree squares and the upper bound n². The latter follows from summing r(x)c(y) over all possible pairs instead of present edges.

Equality of the bounds certifies the frame count from the histogram. An interval of positive width can still contain only one achievable answer. The count of certified frames is conservative. The fixtures include different answers with identical margins. Outside these certificates the release checks recorded answers against the enrolled control. Even an exact replay cannot infer the original variable incidences, independently time the historical workers or certify unobserved data.

## Measurement limits

A logical entry is a forward label or inverse slot. Implicit inverse mappings require no V payload. Descriptor and data counters are distinct touched 64-bit words in their respective arrays. Requested bytes include packed neighbors brought in by the separate 4 KiB buffers. A final refill can be short. These counters exclude S and E degree input and frame headers and cannot reveal physical disk traffic. The verifier checks ascending-reader accounting bounds and compares each side with its complete scan. Exact packed access still depends on the original SEG layout.

The peak lookup and cursor estimate is the largest sum on a single frame. For n entries, the row index occupies 12 ceil(n/64) + 4 bytes. For g columns the column arrays occupy g + 12 ceil(g/64) plus four bytes times the capacity for degrees above 255. The historical u32 vector starts empty and grows from four by doubling. This estimate excludes the schedule, sparse buffers, code, stack and other allocations. Darwin wait4 peak RSS is a separate whole-process observation. A subtraction of two peaks compares two separate maxima.

TRACE records deterministic work once in the order full-row, uniform, mixed, local, full-col. TIME repeats that order then its reverse. Each round pairs all 8,604 frames per arm, including ties and zero-price cases. The measured phases cover margins, setup, row access, column access and final arithmetic. Process wall spans the supervisor's timestamps. The setup phase includes schedule parsing. The difference includes uninstrumented validation, serialization, startup, supervision and roughly 20 ms polling intervals. CPU is user plus system microseconds. The histogram worker is separate. Planner cost is unknown from these tapes. Hash admission and rehash occur around each stage outside worker times and touch the graph. Each worker has a 900 s deadline and an 8 GiB peak RSS acceptance ceiling. There is no cold-cache, randomization, statistical significance or isolated-machine claim.

A publisher must supply all four completed stages and external commitments. Processing stops on any mismatch. The package can additionally enroll failed HIST, TRACE and TIME attempts by their exact incomplete inventory, error class and digest. Original partials and reasons stay with the holder. These commitments cannot recover missing results and provide no basis for imputing observations. A trusted packet digest authenticates the record, subject to trust in the original collector and custody of the digest.

## Falsification checks

The tests enumerate all 511 nonempty 3 by 3 bitmaps and compute answers by visiting each actual arc. Eight miniature stage fixtures cover forced incidence, a large degree exception, opposing local orientations, both states of high and low corners, ties and reversals. These use artificial counters and clocks in memory only. The test process creates miniature commitments, then restores the normal verifier before challenging each seal. It also rejects dimension, slack, mass, order, ledger, word, capacity, answer, defect, clock and process mutations. A single 300-million-vertex class exercises rank compression without expanding vertices.
