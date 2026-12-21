# Registered transfer of the mandatory-read forecast

This expansion uses the [primary forecast](packed-payload-protocol.md)
unchanged. The primary and transfer registrations precede all new query
executions. No observed transfer case may set a threshold, choose a reader,
select a replacement case or alter a forecast.

Generate every ordered conjunction of two or three distinct mandatory
restrictions over the same eleven sets. Excluding the original thirteen
orders leaves 1,087 unseen ordered tuples. They reuse the same physical
indexes. Permutations can have the same semantics, so this tests query
order and binding geometry on one generated graph. It provides no
independent dataset validation.

One three-way case is deliberately chosen by a memory boundary. The other
23 are selected before execution by taking the eight smallest digests for
pairs and fifteen for triples among remaining tuples. Each digest is
SHA-256 of the ASCII string `v1/` followed by the names separated by `/`.
Names and widths come from `role_payload_transfer.py`. The 24 questions
use an 11 MiB cache with forced cursor, hybrid and fence, each with one
fresh and one immediate repeat request per process. Packed policies use
owners, clipped spans, resident edges and role sizing together. All
other settings, resource limits and failure rules remain as registered.

Verify the transfer registration and tests with

```sh
p=bench/vldb/packed_study
python3 -B "$p/role_payload_transfer.py" | shasum -a 256
python3 -B -m unittest discover -s "$p" -p test_role_payload_transfer.py
```

The 144-question-attempt digest must be
`d9e5fcf3716403a4130a5c4e3e44795dcbcec687a1869acb0befa4e1d0698010`.
The full unmeasured census input digest is
`b746e20c64078633684576bcd2e058324e065de755d7b1f2a470bdbde39b518b`.
A model-only census will retain all signed payload and call changes,
including regressions. We will keep its predictions separate from
the observed 24-question transfer.

## A 76-byte margin

The deliberately tight tuple `last,edge,all` has counts 512, 8,192 and
8,193. The largest list is one row past a 16-fold ratio. The shortest is
the source and needs 1,617 encoded bytes. The largest target by encoded
extent is `edge` at 9,819 bytes, despite `all` having one more row.
The predicted request is 84 KiB fixed plus these two lengths, or 97,452
bytes. All three owners are POS. At an 11 MiB cache the 98,304-byte POS
pool pays a 776-byte directory in the matched build and retains 97,528
bytes for admissions. The difference is just 76 bytes. A directory of
852 bytes would exactly fill the budget. At 853 or more bytes the route
requires refusal with these parameters and no borrowing. This prediction
depends on the actual 64-bit directory width, available room, physical
order, compiler and frozen layout. It is no portable cache threshold.
