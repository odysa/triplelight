# Count a three-edge join directly on Coarse

The [experiment](../incidence-packed-01/README.md) asks how much of a compressed adjacency relation must be read to evaluate one exact bag count. It holds storage fixed. The [candidate](candidate/main.rs) consumes packed subject and object-degree columns in order and can advance past whole runs of singleton objects. A [separate oracle](oracle/oracle.rs) evaluates the same count on the original SEG representation using forward labels. The [method](METHODS.md) gives the identity, bit arithmetic, correctness conditions and limits.

The original graph contains 1,253,567,798 triples across 8,604 predicates. The frozen layout selects 4,339 inverse-mode predicates covering 937,257,820 triples. All answers for that roster must match independently. This is one specialized count kernel. It supplies no HTTP, ingestion or end-to-end SPARQL performance measurement.

## Offline checks

Use 64-bit little-endian macOS or Linux, CPython 3.12 and 3.14, Rust 1.100.0 and Bash. Run from this directory. Use trusted local input and tools. Authenticate [SHA256SUMS](SHA256SUMS) against the source release before executing its code. Keep all outputs outside the source tree. Use canonical absolute paths without symbolic links, a private workspace and no concurrent writers.

```sh
set -euo pipefail
umask 077
for py in python3.12 python3.14
do
  "$py" -IBS -Werror release.py check
  "$py" -IBS -Werror workers.py offline
  "$py" -IBS -Werror oracle/fixtures.py offline | cmp - oracle/fixtures.json
  "$py" -IBS -Werror oracle/verify.py offline | cmp - oracle/checks.json
  "$py" -IBS -Werror oracle/switches.py | cmp - oracle/switches.tsv
  "$py" -IBS -Werror acquisition/checks.py | shasum -a 256
done
```

Both final checksums should be `54cc91e76cc32b4efa3f9127b2ffad4eae3f6a019b34bf0be6bae78063ea3050`. The [synthetic fixture](acquisition/fixture.py) constructs 538 inverse predicates including every nonempty 3-by-3 relation. The independent model reconstructs every counter and all eight archived trace digests in [tiny.sha256](tiny.sha256). No full-graph receipt is synthesized here.

## Build and run small cases

No Cargo dependencies are needed. The following commands build three separate binaries in a new directory. Original builds used rustc 1.100.0, commit 0ef1bc386, LLVM 23.1.5, targeting aarch64-apple-darwin. Compiler, path and platform differences can change binary digests.

```sh
X=$(mktemp -d)
X=$(cd "$X" && pwd -P)
rustc +1.100.0 -vV >"$X/compiler"
build_join() {
  rustfmt +1.100.0 --edition 2024 --check "$1"
  rustc +1.100.0 --edition=2024 -Dwarnings -Coverflow-checks=yes \
    -Ccodegen-units=1 -O "$1" -o "$2"
}
build_join prior/main.rs "$X/prior"
build_join candidate/main.rs "$X/candidate"
build_join oracle/oracle.rs "$X/oracle"
(cd "$X" && shasum -a 256 compiler prior candidate oracle >build.sha256)
python3.12 -IBS -Werror workers.py smoke "$X"
python3.12 -IBS -Werror oracle/fixtures.py native "$X/oracle" "$X/tiny-seg" \
  >"$X/seg-fixture.log" 2>"$X/seg-fixture.err"
```

The smoke run compares nine counter-only traces byte for byte with synthetic expectations. The candidate and earlier worker use 320-byte and 272-byte receipt rows respectively. The oracle separately enumerates literal bag bindings, tests four stripe sizes, and rejects malformed inputs. The smoke run does not authorize a full campaign. The original acquisition below also requires its complete 28-worker pilot including twelve specific refusals.

## Recreate the two inputs

Start with the authenticated 8,004,449,712-byte `TLSEG001` snapshot described by the [original conversion](../incidence-billion-01/README.md). Set `GRAPH` to its canonical absolute path. Follow the [Coarse source instructions](../incidence-coarse-source-01/README.md) through the full acquisition and verification of both predicate-first triple orders. Set `IMAGE` to that run's `result/image.coarse`. Coarse builds its plan from the [public census](../incidence-reversible-01/evidence/frames.tsv) before any join answers are available.

```sh
SIB=$(cd .. && pwd -P)
PLAN="$SIB/incidence-coarse-source-01/core/plan.tsv"
FRAMES="$SIB/incidence-reversible-01/evidence/frames.tsv"
check_hash() {
  printf '%s  %s\n' "$1" "$2" | shasum -a 256 -c -
}
SEG=4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8
check_hash "$SEG" "$GRAPH"
check_hash 61068f8448415f67e2f9585ca8bf236f4c5253257d17c30efbbcc298005fcb50 "$IMAGE"
check_hash 6b7669d42c2f97346da8ce2ecd28d58607281172a9cfe72a0f91762b57e26702 "$PLAN"
check_hash 52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef "$FRAMES"
TRUTH="$X/answers.tsv"
"$X/oracle" "$GRAPH" >"$TRUTH" 2>"$X/audit.tsv"
check_hash "$SEG" "$GRAPH"
check_hash 92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58 "$TRUTH"
check_hash 8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15 "$X/audit.tsv"
for py in python3.12 python3.14
do
  "$py" -IBS -Werror oracle/verify.py "$TRUTH" "$X/audit.tsv" "$FRAMES" >"$X/$py.json"
done
cmp "$X/python3.12.json" "$X/python3.14.json"
```

## Recover the historical control

The complete collector requires a previous generation's exact, untimed guard trace. We omit that full per-predicate data file. [workers.py](workers.py) can regenerate it with the original [six-file reader](prior/SOURCE.sha256) on the verified Coarse image. It uses the same locked immutable-file contract as the collector. Never map an input that any writer could replace or truncate, including through another link. An advisory lock alone cannot ensure safety.

```sh
(cd "$X" && shasum -a 256 -c build.sha256)
python3.12 -IBS -Werror workers.py guard "$X" "$IMAGE"
K="$X/acquisition"
KIT=fd0ee75e5195b076921c7d9198f5b5dec8500eeaa5f03275d5dcf1ad4b92b1ec
python3.12 -IBS -Werror release.py restore "$X/prior-run/guard.tsv" "$K"
check_hash "$KIT" "$K/SHA256SUMS"
(cd "$K" && shasum -a 256 -c SHA256SUMS)
```

[release.py](release.py) requires both the raw and compressed guard hashes and restores the single omitted terminal LF in the archived checker. Exact reconstruction was checked with zlib 1.2.12, gzip level 9, zero mtime and OS byte 19. Other encoders can differ. If available, a locally held original `guard.tsv.gz` can be supplied as the restore input instead. A mismatch stops restoration. Do not substitute a new candidate trace, change the pins or skip the guard check.

## Acquire with the exact historical gate

Set the environment below and run the shell block in [the archived procedure](acquisition/README.md#run-and-replay), starting with `set -euo pipefail`. Use the restored directory for K. The original campaign ran mini, freeze, trace and time. Omit the explicitly optional axes commands for that scope. Run time only in a reserved idle window. Retain all logs and every failed attempt.

```sh
SRC=$(cd candidate && pwd -P)
BIN="$X/candidate"
OUT="$X/campaign"
(cd "$X" && shasum -a 256 -c build.sha256)
python3.12 -IBS -Werror "$K/gate.py" check "$KIT"
```

The historical gate commits the binary, source, input generation, prior guard, complete plan and oracle truth before the first measured trial. Its selected answer identity is `6f8e8a4c585460cfcc7c1eef7cf96b57281ac37e35faf629a3ba8060c825cd04`. Historical stage seals below identify the original private inventories. New clocks and host records produce different seals. Preserve each new seal outside its acquisition, replay independently with the second interpreter and retain every loss. The [public evidence](../incidence-packed-01/README.md) has its own offline checks.

| Stage | Original evidence manifest SHA-256 |
|---|---|
| mini | `479bac882b6a709939e6ce09f3c619d32e5d474f0195244764c522eb1bc33fe7` |
| freeze | `094dc9b664cdfbe3bf042dff7403da91f040be237ee2e66a5e7af9682fb941cb` |
| trace | `cbbc96f0c738fce7115903edcdd8f0e7a0945138ab2b373425c361ca75138930` |
| time | `c3bc78f27ba6279ce5b1dbaf9b8edc8da0a20f785e37fab32331e1d02b4fe0c8` |
