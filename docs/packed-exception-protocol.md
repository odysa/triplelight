# Protocol for the bounded exception-list experiment

This protocol follows the [one-bit release](packed-verified-ranks.md).
SP² is development data. Inspection of its shared POS ranks suggested
that small numbers of exceptional gaps may be useful. All policies
remain opt-in. Other TripleLight investigations have already used
the three other projections. Their held-out status applies only to
the ordering, capacity and gap rules of this operator.

## Fixed operator

Keep the old controls and add `TL_PACKED_CERTIFICATE=patches` on the
same executable. A full checked reference first tries the existing
one-bit consecutive proof. On failure it can describe up to eight
exceptions to a unit step. Each exception uses an unsigned byte
for the position of the next subject and two bytes for the excess
over a unit step. A larger gap, ninth exception or unavailable slot
falls back to ordinary access. The last ID comes from the existing
directory. A single table has 256 slots, with at most eight probes
per lookup and immutable first-writer entries until eviction of
the whole charged table. There is no query-dependent resize,
replacement tuning or key reordering. Keep the one-eighth pool and
1 MiB admission ceilings. Keep end trimming and validate every
eligible block with the ordinary rules before first publication.

## Data

The graph digests below identify the exact N-Triples inputs. The
first two public projections come from the unified storage study.
The compact graph comes from the public YAGO panel.

| Role | Graph | SHA-256 |
|---|---|---|
| Development | SP² 1M | `bca8c1206c53fee84dda0ffce13ef1f897ef609ef92dc324abd7f628beadfcb6` |
| Primary holdout | cit-HepTh | `1c8a1fb09b45a21a7a976aaa3ee79ed2fdf4d6ccd6af538eae627853556a1645` |
| Secondary | Gene Ontology | `b6dc78e275585fb709a7c20f51cc261b8f530da44dfeab771751d6576c29178c` |
| Secondary | compact | `bfdf618c237b6cee359d1b9e321ba0a0a1f054d356fc298ea1c8339f24115ec2` |

Use four-order V6 adaptive stores built by
`55fd50c1e349afde8d337f4d089cff0f5493d42e`. A keeps independent
permutations. AS shares POS with a 64-byte call charge. For each
additional graph also build AS0 with the call charge removed.
Report both, including stores with no opportunities. The SP²
comparison uses its existing A and AS stores.

## Selection and checks

- Scan all blocks for references and eligible complete ranks. Verify
  the subject list against independent SPO and the full POS against A.
- SP² retains its original complete borrowed-prefix population and 23
  directly projectable keys. On the other graphs take up to 23 keys
  per store in decreasing order of degree, prioritizing keys with a
  full borrowed rank and breaking ties by the native prefix IDs.
  Use the same keys in all arm comparisons within a store. Retain
  the zero-support case even when all keys are ordinary.
- Replay native ordered streaming and counts across a fresh and a
  repeat pass. For paired query evaluation use every unordered pair
  with repetition in the above panels. Compare HTTP and Rust ID
  results with exact independently counted SPO intersections.
- Compare decoded controls, grouped shared reads with clipped endpoints,
  one-bit reuse and the new policy. Measure stream and retained paths,
  total calls, requested bytes across every slot, live bitmap and
  table charges, activation and paired increases, ties and decreases.
  Preserve request failures and changed legal demand separately.
- These are shared-host diagnostic experiments. No latency, throughput,
  physical disk or production default claims follow.
