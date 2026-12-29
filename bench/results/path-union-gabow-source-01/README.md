# Reconstruct the sparse path-search variants

**K and G use the same selector in different source trees.** Each process caches its policy. To exercise either search, choose its executable first and set `TL_PATH_UNION=sparse` before launch. Leaving the variable unset runs the ordinary path code in that executable. The experimental search stays off by default.

| Variant | Cumulative patch | Changed files | Selected inputs |
|---|---:|---:|---:|
| Stock at commit `56228c321436fb82d59cb467b9b6cee4ba511db8` | none | 0 | 632 |
| K, sparse inverse with Tarjan frames | `4f31daf7f354` | 20 | 642 |
| G, sparse inverse with Gabow root candidates | `b83a972320ba` | 20 | 642 |

[The full identities](identity.json) record each cumulative patch digest, the digest of its 20-file overlay manifest, and the digest of all 642 selected input hashes. The experiment [changes three files](bridge.diff.xz) between K and G. One adds an empty constructor for the rank hierarchy, another replaces the sparse traversal and its tests, and the third updates the pressure controls. The selector, other traversal arms, original fallback, and result-emission code are identical.

## Replay without a compiler

From this packet run `PYTHON=python3.12 sh verify.sh` or use CPython 3.14. The scripts use the standard library and the following frozen siblings of the same results directory.

* `path-union-source-01` supplies `sources.json`, `revisions.xz`, `overlay.py` and `history.py`.
* `path-union-wd-01` supplies `integration.json.xz` and `source/stock.sha.xz`.

Pass `--results DIR` if those siblings are staged elsewhere. Verification never reads a current checkout's Rust files. It checks the packet inventory and authenticates the six archival inputs before loading the two pinned helper modules. It reconstructs K from the archived integration texts, reverses it to recover the ten modified stock files, and checks them against the stock inventory. All three files modified by G were originally additions in K. Replacing just those three addition sections yields the 175,199-byte cumulative G patch. Exact hunk positions, Git blob prefixes, both cumulative SHA-256 digests, and both forward and reverse applications must agree. The incremental patch must also match a fresh unified diff byte for byte.

Offline replay checks 20 file bodies and all 642 manifest entries per variant. For the other 622 bodies use `--history` with a full local clone containing both commits in the source packet. The history reader disables lazy fetching and checks both selected Git trees and both Cargo locks. Neither check certifies a particular executable or replays a workload.

```sh
root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
PYTHON=python3.12 sh verify.sh --history "$root"
python3.12 -IBS -Werror bridge.py --patches "$work/patches"
for variant in stock K G; do
    python3.12 -IBS -Werror bridge.py --history "$root" \
        --variant "$variant" --out "$work/$variant" || exit 1
done
```

The patch export works without history and recovers `K.diff`, `G.diff` and `K-to-G.diff`. The optional source exports contain `tree/` and `inputs.sha256`. Treatment exports also contain `SOURCE.sha256` and `treatment.diff`. Export targets must be new. With Rust 1.100.0 and the locked dependencies already available, run the embedded regression tests separately.

```sh
for variant in K G; do
    (cd "$work/$variant/tree" &&
     CARGO_TARGET_DIR="$work/$variant/target" cargo test --offline --locked \
       -p triplelight-exec path::cycles::union) || exit 1
done
```

## Search invariant and cost

K remembers the next successor in each DFS frame. G stores the current cursor once. On descent, the child rank is the parent's last matched successor. On return the parent can resume at the child rank plus one, even if the child stays active. An active slot holds its rank with one self-loop flag and its predecessor in a 64-rank bucket. Popping a component in reverse discovery order restores all bucket heads. A lookup inspects at most 64 distinct slots.

The DFS calls and Gabow root candidates are increasing subsequences of the unresolved slots. Each stack sets bit `c−1−slot` at capacity `c`. A cached minimum is its top. On pop, a hierarchical successor lookup finds the next lower live slot without scanning returned siblings. Each vertex enters and leaves each stack once. With height `h` of the 64-way hierarchy, these stack operations cost `O(nh)` in total and top inspection costs `O(1)`. The inherited rank domain bounds `h` by six. The bound excludes ordered successor probes, ID decoding, and output.

Root candidates partition the active suffix into mutually reachable blocks. A link to an active slot joins the blocks back to the target block because the discovery chain already leads from that block to the current call. Pop roots strictly above the target slot. Once the top root is slot zero, no visited edge can merge more blocks. Probe the tree root itself once to preserve a singleton loop. A completed root closes its suffix, and only a singleton lacking a loop loses membership. Materialization restores the order of first-subject occurrences in a separate pass.

## A one-byte admission check

[The integer replay](capacity.py) models the Rust pressure tests on a 64-bit layout with 24-byte vector headers. The test graph has a loop at each end. Adding one forward bridge joins two search trees while only the loops can return. Maximum active length increases from `n−1` to `n`. At 65,536 ranks K runs out of representable slots only in the linked case. G can represent both.

Let `B(n)` be eight times the sum of the successive rounded-up divisions by 64 through the first one. For `n` candidates, `c` admitted slots and `a` allocated slots, G charges the following component bytes.

```text
2 B(n) + 4 ceil(n / 64) + 2 B(c) + 24 ceil(c / 512) + 8 a
```

The 512-slot pages are charged before allocation. A later competing reservation may still cause refusal. For the linked case `a = c = n`. Contiguous IDs need a 512-block directory of 20,480 bytes and no residual words. The fixture charges 32 bytes for the input and 144 for two arm records with stateless probes. The predicted search peaks are 585,416 bytes for 65,535 candidates and 585,424 for 65,536. Both fit 1 MiB. Removing one byte from either exact peak makes the last slot unaffordable. The test checks the latter refusal against the observed reservation peak on its own build.

Output has independent admission. A 65,536-member ring at this width requires 2,097,152 bytes for rows alone, so the 1 MiB attempt must discard its private work. These figures model this fixture's logical reservations. They omit allocator overhead, backend caches and process memory. G also pays extra fixed metadata on tiny inputs. The tests cover cancellation, exact answers on every four-vertex digraph, active siblings, asymmetric seek counts, and a competing charge during page growth.
