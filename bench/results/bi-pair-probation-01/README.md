# When should a cold column get one more chance?

**A single extra chance avoids a transient pair build at three of 64 starting offsets** in a controlled two-column trace. Both columns fit and the next query can use them. A second fixture shows why a column that already tried to build needs different treatment. This supplement contains source, focused test records and a finite model. It makes no timing claim. Leave the experiment disabled by default.

## What changes

The [adaptive predecessor](../bi-pair-adaptive-01/) asks for a joint projection only when ordinary key and value columns cannot serve this ranked fold. A first pair request records the ordered predicates and key domain. Previously the next eligible request could scan even if the ordinary columns were still on first-touch probation.

PB459 passes a scheduling hint through the experimental `Snapshot::pair_projection` interface. The disk directory inspects ordinary metadata under its existing lock. The overlay still requires both base prefixes intact. The wide-table wrapper forwards the hint. An override of the prior experimental method needs the extra argument.

```mermaid
flowchart TD
  A[Adaptive ranked fold] --> B{Ordinary fold available?}
  B -->|yes| C[Use ordinary columns]
  B -->|no| D[Check pair hit and existing admission guards]
  D -->|first eligible miss| E[Remember request]
  D -->|eligible repeat| F{Still on first-touch probation?}
  F -->|yes and never deferred| G[Mark deferred and fall back]
  F -->|otherwise| H[Try bounded pair build as before]
  G -->|next eligible pair attempt on same pending request| H
```

* Only `TL_PAIR_FOLD=adaptive` can defer. Forced `projection` and `prefix` use the independent schedule. An unset selector leaves pair selection off.
* Both ordinary entries must exist, at least one must be unready and **every** unready entry must have heat below two at its last touch. A terminal encoding rejection vetoes deferral. A capacity refusal at heat two also vetoes it, even if the next probe ticks into a new epoch. Inspecting the pair advances no ordinary clock.
* A matching live pair still wins. Only the pending state `Seen` can change to `Deferred`. A subsequent otherwise eligible request with this same pending identity can attempt a build even if still cold. Another request may replace that identity. Pins, work limits, concurrent builds, capacity and encoding can still prevent installation. There is no general progress bound.

## Why exactly three offsets?

The [model](model.py) starts with fresh predicates and `n` unrelated ordinary probes, then probes key and value in that order on each query. Assume distinct functional predicates, no contention or eviction, successful encodings, adequate capacity and work allowance, and a fold whenever both ordinary columns are ready. The first touch sets heat to one. Each later touch halves heat once per crossed 64-probe epoch before adding one, capped at 15. The clock advances **before** each ordinary probe.

For predicate position `i` equal to one or two, the first two touches are at `n+i` and `n+i+2`. The second touch reaches two exactly when `floor((n+i)/64) = floor((n+i+2)/64)`. A split leaves heat one. Once admitted, a column stays resident in this fixture.

| Prior probes | Ready on query 2 | Previous adaptive policy | PB459 |
|---|---|---|---|
| 0–59, 63 | Both | Ordinary fold | Ordinary fold |
| 60 | Key | Build pair | Defer |
| 61 | Neither | Build pair | Defer |
| 62 | Value | Build pair | Defer |

All 64 cases can use both columns on the next immediate query. In particular, at 63 the boundary precedes the first key touch. The [full enumeration](phases.tsv) checks the heat recurrence against the independent floor calculation. The Rust test uses both admission hints **behind the same ordinary gate**. It does not force a projection when both columns work. At offset 62 another 64 unrelated probes between queries two and three keep the key cold. PB459 then builds on query three. Both columns work on query four. These offsets give no estimate of workload frequency or benefit. Deferral can cost a fallback when a pair would have helped.

**The earlier clean starts do not exhibit this mechanism.** Zero preload admits both feasible columns together. The [predecessor diagnostics](../bi-pair-adaptive-01/diagnostics.tsv) show four adaptive workers at each scale across Rust IDs and HTTP. At scale 1, all 44 eligible warm calls used columns. At scale 11, the key failed its encoding check and four pair builds led to 40 hits. These are separate diagnostic workers. PB459 cannot explain those observations or resolve the prior 80 scale-11 Q4 answer failures. No predecessor measurement is reassigned to PB459.

## Capacity counterexample

With `N = 2^20` subjects and two predicates, each direct column charges `4N + 24 = 4,194,328` bytes. Two exceed the 7 MiB allowance. One plus a pair fits at nominal capacity, with `2N` code bytes, 12 offset bytes and 4,096 reserved eight-byte object IDs, totaling 6,324,260 bytes including the column. The Rust test checks actual heap charges, a pinned key, zero-work pair hits and reuse after 512 unrelated probes. Staging has a separate allowance. These are cache payloads, excluding process overhead.

The two keys divide the subjects in half. Only the first quarter has value 21, the remainder has 20. The two packed counts per key, all and value 20, must decode to `(N/2,N/4)` and `(N/2,N/2)`. The arithmetic check in Python uses four constant intervals.

## Offline verification and recovery

Install beside [bi-pair-fold-01](../bi-pair-fold-01/) and [bi-pair-adaptive-01](../bi-pair-adaptive-01/). Run from this packet with the Python standard library. Keep outputs outside the packet. Use `--fold` and `--gate` for alternate locations.

```sh
python3.12 -IBS -Werror verify.py --tests
python3.14 -IBS -Werror verify.py --tests
D=$(mktemp -d)
python3.12 -IBS -Werror verify.py --extract "$D/source"
```

[Source checks](source.py) recover the adaptive cumulative diff from the earlier packets and apply the [compressed edits](deltas.xz). They pin all four reconstructed patches and check that the incremental and cumulative routes agree, representing unspecified source lines by distinct symbols. Each intake has its own focused manifest.

| Starting point | Apply once | Result |
|---|---|---|
| [Adaptive tree](../bi-pair-adaptive-01/METHOD.md) | `probation459.patch` | Initial PB459 |
| Initial PB459 | `allphases.diff` | Final PB459, test expansion only |
| #795 | `intake01.diff` | Initial PB459 |
| #795 | `intake02.diff` | Final PB459 |

Choose one route. The final cumulative SHA-256 is `c2d11a14cc3ed09867d1cd98f5af0418e68331fe1c8a4c7e200c492356fe6473`. The recorded tree is `acdf814a37e7522c91a080d997ad71f35fe22014`. Optional `--base-source DIR` checks all 13 touched paths against a clean #795 source directory. `--adaptive-source DIR` checks the seven edited predecessor files. These checks verify file contents. They do not reconstruct the entire repository tree.

### Focused Rust coverage

Both [initial](focused01.sha256) and [expanded](focused02.sha256) runs recorded 30 distinct passing tests each. [The roster](tests.tsv) includes four core, 14 reader, one fold, five aggregate and six ordering tests. The two additional smoke executions repeat reader tests. The final boundary test includes 128 combinations and one gap case within one test. Both lint and structural checks returned zero. The logs recorded redundant homepage warnings and one known structural finding.

Public replay checks the roster, return-code hashes and recorded structural result. Raw streams are omitted. With retained private logs, `--original DIR` rechecks both manifests and derives the same inventory independently from each test stream. Without those streams, the mapping from logs to test names is an attestation. This packet cannot establish full workspace correctness or prove which source produced a log.

For a fresh run in a disposable, clean #795 checkout with locked dependencies and toolchain cached, use the extracted cumulative patch. This is a test recipe, separate from offline evidence verification.

```sh
set -eu
test "$(git rev-parse HEAD)" = e2bd37c96d01721388d3878f0d349fba43295bdf
git apply --index "$D/source/intake02.diff"
test "$(git write-tree)" = acdf814a37e7522c91a080d997ad71f35fe22014
unset TL_PAIR_FOLD TL_TEST_PAIR_CHILD
export CARGO_NET_OFFLINE=true RUSTUP_TOOLCHAIN=1.100.0
cargo test --locked -p triplelight-storage --lib disk_snapshot::columns::tests::adaptive_pair_
cargo test --locked -p triplelight-storage --lib disk_snapshot::columns::tests::
cargo test --locked -p triplelight-storage --lib disk_snapshot::pair_fold::
cargo test --locked -p triplelight-core --lib column::pair::tests::
cargo test --locked -p triplelight-exec --lib agg::shared::tests::
cargo test --locked -p triplelight-exec --lib expr::order::iri::tests::
ci/deslop.sh
```
