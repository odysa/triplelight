# Whole-list counting from degree margins

This packet supplies the source for a four-stage experiment on one immutable numeric RDF graph. Each predicate gives a simple bipartite graph with subjects as rows and objects as columns. Each distinct edge contributes its row degree times its column degree. Their sum counts all bindings of the same-predicate three-edge pattern, including repeated uses of an edge.

| Stage | Input | Output and trust boundary |
| --- | --- | --- |
| HIST | Registered SEG and earlier count oracle | Positive degree frequencies for both axes of every predicate. The gate checks edge mass, moments and feasibility. Moments alone do not determine the incidence. |
| PLAN | Authenticated HIST frequencies | Deterministic policy and ledger of logical list entries. The planner sets both message and price to degree. |
| TRACE | SEG, HIST and PLAN | Five workers, one per mode. Every frame must match the oracle and the planned work. |
| TIME | Same inputs and accepted TRACE | Two rounds in opposite order, matching TRACE work and counts in fresh processes. |

The census contains 8,604 predicates and 1,253,567,798 distinct triples. No graph image, term dictionary, native executable or measurement is bundled here. [The companion evidence](../incidence-margin-01/README.md) contains the recorded trial. No engine query path is involved.

## Inspect and restore

Start in this directory with Bash, CPython 3.12 and 3.14 and shasum. Use private, physical absolute paths, no links or concurrent writers. Set SOURCE_PIN to the independently trusted SHA-256 of this packet's SHA256SUMS and WORK to an existing empty directory outside both packets. Check the trusted digest before running code. Without --pin the release command checks internal consistency only.

~~~bash
set -euo pipefail
umask 077
printf '%s  SHA256SUMS\n' "$SOURCE_PIN" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror release.py check --pin "$SOURCE_PIN"
SRC="$WORK/src"
python3.12 -IBS -Werror release.py restore --pin "$SOURCE_PIN" "$SRC"
H="$SRC/marginreal1264/hist"
X="$SRC/marginreal1264/exec"
SOLVER="$SRC/margin1261"
PACK="$SRC/supporttruth1179"
HKIT=d9a338550cffbf441822f097c7f91602459bb137a2cb20d1aa84f9900e510413
XKIT=b8ea8ca936087a8af0074ee98199ffb1b4ada17055171183390aade209c720e5
~~~

Two executable scripts in the archive originally ended with a blank line.
The repository templates [gate.py.in](marginreal1264/exec/gate.py.in) and
[tests.py.in](marginreal1264/exec/tests.py.in) each omit the last LF.
Restoration adds that byte before verifying the historical digests. Run
the stage commands on the restored tree.

The 40 restored files retain the original relative names and bytes. They comprise the two sealed stage kits, the sealed [independent audit](marginaudit1262/README.md), four planner scripts and two synthetic input generators. The separate historical planner snapshot first.py is used only when MARGIN_REVISION=first. The registered current [plan.py](margin1261/plan.py) hashes to fc28e02da311b682576d87c294d7993cd1714e375ee9f3c2ca75530ffec2e97d. The outer manifest also covers this guide, release.py and tests.py. Keep generated files outside the authenticated trees.

### Small source checks

~~~bash
unset MARGIN_REVISION
for py in python3.12 python3.14
do
  "$py" -IBS -Werror tests.py
  "$py" -IBS -Werror "$SOLVER/tests.py" tiny
  "$py" -IBS -Werror "$SRC/marginaudit1262/verify.py" tiny
  "$py" -IBS -Werror "$H/tests.py"
  "$py" -IBS -Werror "$X/tests.py"
done
~~~

The wrapper tests restore a temporary copy, reject source and table mutations, check a synthetic inversion of the oracle format, and compare uncompressed execution with direct counts and compressed plan prices on 77 neutral inputs. The planner tests cover forced, one-sided and both corner choices. The audit separately enumerates small binary matrices and indistinguishable observations. None of these checks opens a corpus or starts a native process.

## Replay historical evidence without SEG

Set EP to the trusted digest of the companion evidence packet's SHA256SUMS. Authenticate that packet according to its guide. Its restore command returns the four original stage directories. FRAMES is the [predicate census](../incidence-reversible-01/evidence/frames.tsv). Use a filesystem with the original bytes and LF line endings.

~~~bash
BASE=$(cd .. && pwd -P)
FRESH="$WORK/stages"
(cd "$BASE/incidence-margin-01" && python3.12 -IBS -Werror release.py restore "$EP" "$FRESH")
HIST="$FRESH/hist"
PLAN="$FRESH/plan"
TRACE="$FRESH/trace"
TIME="$FRESH/time"
FRAMES="$BASE/incidence-reversible-01/evidence/frames.tsv"
REF="$WORK/recovered"
python3.12 -IBS -Werror release.py recover --pin "$SOURCE_PIN" \
  "$HIST/control.tsv" "$FRAMES" "$REF"
~~~

Recovery joins ordinal HIST controls to the pinned ascending predicate roster, converts row and column statistics back to outgoing and incoming fields, and recovers the stripe count using 24 × 2²⁰ columns per stripe. Both reconstructed transcripts must match the pre-existing independent hashes in [checks.py](marginreal1264/hist/checks.py) before any files are written. This establishes byte identity with those prior commitments. A new independent evaluation requires the original graph.

The following commands extract the stage digests from the authenticated restoration. This step relies on EP and an immutable workspace. Hashes calculated from arbitrary local files would carry no independent authority. The HIST audit prints the separate digest of hist.tsv in its hist field. The commands below use that field only after a successful audit and regenerate all three planner files in a fresh directory.

~~~bash
read -r HPIN _ < <(shasum -a 256 "$HIST/EVIDENCE.sha256")
read -r PPIN _ < <(shasum -a 256 "$PLAN/summary.json")
read -r TPIN _ < <(shasum -a 256 "$TRACE/EVIDENCE.sha256")
read -r TIMEPIN _ < <(shasum -a 256 "$TIME/EVIDENCE.sha256")
python3.14 -IBS -Werror "$H/gate.py" audit "$HKIT" "$HIST" "$HPIN" \
  "$REF/answers.tsv" "$REF/audit.tsv" > "$WORK/hist-audit.json"
HD=$(python3.12 -IBS -Werror -c 'import json,sys; print(json.load(sys.stdin)["hist"])' \
  < "$WORK/hist-audit.json")
python3.12 -IBS -Werror "$SOLVER/solve.py" "$HIST/hist.tsv" "$HD" "$WORK/replanned"
printf '%s  %s\n' "$PPIN" "$WORK/replanned/summary.json" | shasum -a 256 -c -
for name in summary.json costs.tsv policy.tsv
do
  cmp "$WORK/replanned/$name" "$PLAN/$name"
  cmp "$PLAN/$name" "$TRACE/$name"
  cmp "$TRACE/$name" "$TIME/$name"
done
for stage in "$TRACE" "$TIME"
do
  cmp "$HIST/control.tsv" "$stage/control.tsv"
  cmp "$HIST/EVIDENCE.sha256" "$stage/hist.sha256"
  cmp "$HIST/report.json" "$stage/hist.json"
done
python3.14 -IBS -Werror "$X/gate.py" audit "$XKIT" "$TRACE" "$TPIN"
python3.14 -IBS -Werror "$X/gate.py" audit "$XKIT" "$TIME" "$TIMEPIN" "$TRACE" "$TPIN"
~~~

The original gates check admission, per-frame answers, counters and recorded process observations. This path cannot independently establish the original execution, timing or integrity of the SEG image. Preserving a failure or partial directory never promotes it to a complete stage.

## Acquire a new trial

Use Apple Silicon Darwin, Rust 1.100.0 and the original immutable, producer-verified SEG. The registered image is 8,004,449,712 bytes with SHA-256 4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8. Keep each build, stage and attempted retry in a fresh external location. Record new binary and evidence digests independently.

Follow the [oracle instructions](../incidence-packed-source-01/oracle/README.md) with the same FRAMES and graph. Its source SHA256SUMS hashes to 0735529c9fa87f55baa2d869250e640c500b1189170935fb83421dffd290f8c3. This traversal counts forward labels to obtain incoming degrees. Supply its answers.tsv and audit.tsv to HIST. Generate the small fixture separately.

~~~bash
python3.12 -IBS -Werror "$PACK/fixture.py" write "$WORK/neutral"
TINY_SEG="$WORK/neutral/graph.seg"
~~~

Follow the [HIST guide](marginreal1264/hist/README.md) from H with KIT set to HKIT. Run and audit tiny and real separately. Retain the real folder as HIST, its evidence digest as HPIN and its hist field as HD. Set PLAN to a fresh path. Run the planner below and record the displayed summary.json hash as PPIN.

~~~bash
python3.12 -IBS -Werror "$SOLVER/solve.py" "$HIST/hist.tsv" "$HD" "$PLAN"
shasum -a 256 "$PLAN/summary.json"
~~~

Follow the [execution guide](marginreal1264/exec/README.md) from X with KIT set to XKIT and a new build directory. PACK and SOLVER were set at restoration. Run the synthetic controls and failure checks. Then use the real SEG, HIST, HPIN, PLAN and PPIN. Complete and audit TRACE before TIME. Preserve each failure and all unissued work.

Interpret the five arms under their shared setup. Full-row and full-col read all entries of one orientation. Uniform picks an orientation per predicate, local picks per variable interval, and mixed can exploit a two-sided cut. A logical list entry, a requested payload byte and a byte on disk are different units. Worker clocks exclude the earlier HIST and PLAN stages. Admission hashing touches the image before measuring. Both rounds and any slower observations belong in the report.
