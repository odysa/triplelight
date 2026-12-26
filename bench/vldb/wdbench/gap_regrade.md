# Separate W1 agreement with later mapped-HDT answers

The primary [four-run comparison](gap_compare.md) continues to use all
1,249 isolated V3 references. A second check asks whether previously
unverified complete answers agree with later independent typed bags.
The target studies used historical results to choose cases. This
post-hoc comparison supports neither a held-out coverage estimate nor
a performance claim.

| Source | Controls | Targets | Complete isolated references | Rows in those bags |
|---|---:|---:|---:|---:|
| [Earlier two-column pairs](../../results/wd-hdt-pairs/registration.json) | 3 | 3 | 2 | 8,484 |
| [Original path witnesses](hdt_witness.md) | 10 | 14 | 14 | 328,318 |

The 16 complete targets are distinct and disjoint from V3. Together the
two sources and V3 supply 1,265 reference identities out of 2,658. One
additional target, `c2rpqs/469`, exceeded the HDT row limit. It keeps its
reference refusal and the original worker outcomes. The control
`c2rpqs/239` occurs in both studies. Pair target `c2rpqs/507` doubles
as a witness control and contributes once. No control earns extra credit.

```text
four original gap_pack archives -> unchanged V3 comparison and commitment
                   |
          W1 roster + digest
                   |
  sealed HDT projections -> 16 disjoint joins -> separate agreement masks
```

## Reference replay

The [public projection](../../results/wd-hdt-witness/supplement.json)
contains each registered control and target in order. Complete bags carry
their length, typed multiset SHA-256 and distinct blank-node count. The
sole refusal carries only its status. Local paths, query text, RDF terms,
blank labels and raw timings stay private.

Public replay checks the sealed projection digest, Java source hashes,
registered graph, dependency commitments and decoder identities. It
reconstructs the runtime hashes from the registered syntax, class digests
and build metadata. It checks each control against the earlier reference,
the witness lengths and the equal-length positive and reflexive bags.
It cannot derive a bag or the omitted raw ledger from hashes. With the
original private files, replay both collectors' independent verification
gates and compare the projected bytes from the repository root.

```sh
python3 -B -m bench.vldb.wdbench.gap_supplement \
  "$SOURCE" "$ISOLATED_V3" "$PAIR_CAPTURE" "$WITNESS_CAPTURE"
python3 -B -m unittest bench.vldb.wdbench.test_gap_supplement bench.vldb.wdbench.test_gap_regrade
```

The private command requires the frozen original query checkout, its full
V3 export and the sealed capture directories. It makes no graph calls.
The public comparison requires only the repository and four anonymous
archives. It does not supply an updated runner reference.

## W1 roster

Use the [original gap_pack procedure](gap_pack.md) first. The four
archives must retain the registered order, full schedule, same boot,
same import and store, primary reference, worker revisions and binaries.
The stock A arm has no treatment. P uses the paid-pivots chain, anchors
product, automatic SIP, frontier handoff and meeting CRJ together.
The protocol fixes four Rayon threads, a 12 GiB worker group with
swap off, 1 GiB query memory, 6 GiB process cache, 100,000 rows,
32 MiB and a 60-second deadline with two seconds of grace.

The first stock IDs receipt, samples and coverage hashes are fixed in
[gap_roster.py](gap_roster.py). Create the roster once after all four
archives are complete. Record the printed SHA-256 independently and
pass that original value as `LOCK` on replay. Rebuilding a roster from
changed inputs cannot establish identity with an earlier campaign.

```bash
packs=("$OUT"/{A-ids,P-ids,P-http,A-http}.json.gz)
python3 -B -m bench.vldb.wdbench.gap_roster "${packs[@]}" --output "$ROSTER"
```

The roster binds archive bytes, raw receipt and ledger hashes, worker
identities and effective policies for each slot. The registered collector
revision and its `run.py` digest are **external declarations**. The
gap_pack format does not attest the collector revision. Verify the
declared source independently where the original commit is available.

```sh
git show 5a491dde106e8357455ea61f57ec193e1d8e1477:bench/vldb/wdbench/run.py | shasum -a 256
```

## Read the report

```bash
python3 -B -m bench.vldb.wdbench.gap_regrade "${packs[@]}" \
  --roster "$ROSTER" --roster-sha256 "$LOCK" --output "$REPORT"
python3 -B -m bench.vldb.wdbench.gap_regrade "${packs[@]}" \
  --roster "$ROSTER" --roster-sha256 "$LOCK" --check "$REPORT" --sha256 "$REPORT_SHA"
```

Each slot retains its complete primary outcome counts and the full
2,658-case denominator. The report commits to the exact original
answer-only comparison bytes. Only a complete answer previously labelled
`unverified` can agree with a supplementary bag. All three fingerprint
fields must agree. A tie in the reported count after a refusal earns
no typed credit. Every failure keeps its original status. The union
column adds agreements on disjoint populations without changing the
primary labels.

Overlap masks follow A IDs, P IDs, P HTTP, A HTTP. Each bit means exact
agreement in that slot. The all-zero mask preserves keys with no agreement.
Primary and union masks cover 2,658 IDs. Supplementary masks cover 16
eligible references and split by source. A clean report can include
timeouts or memory limits. Exit 1 retains primary issues or supplementary
disagreements, including disagreements in available refusal counts.
Exit 2 rejects invalid evidence or stale replay bytes.
