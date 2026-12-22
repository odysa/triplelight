# Independent replay of live rank lookups

A leader arrival can settle a property-path endpoint and move a
cursor's search position. A pure ID comparison count misses the
distinction between an interior equality that earns new credit
and one at an already issued owner. The native verifier checks
lookup charges together with all semantic and storage counters.

```text
raw ordered leader observations
  -> old active masks and rank/gap coordinates
  -> projected pinned trees or filtered bucket classes
  -> exact expected counters on each request
  -> compare with receipt, normalize to historical Finger
  -> check the earlier forecasts and the original native receipt
```

## Inputs and checks

The [model](role_projection_model.py) uses the fixed 46 graph
images, two path forms, four policies and six views. It prepares
all 2,208 predictions per arm independently of the role worker.
The [native checker](role_projection_native.py) reads either the
original campaign directory or the compressed archive. Both
modes verify the executable identity in each plan, the image,
demand, slot, command, status and reply. Raw directories additionally
require exact source, executable, driver, registration and
forecast pins. Archives require the externally supplied index
digest and every payload checksum. Partial inspection is available
only on raw inputs. It never earns a complete result.

* [Hull](role-live-hull.md) replays the old masks for every
  comparison tree. A position skipped because the order is
  forced still consumes its scheduled node when present.
  A moved pivot counts only its actual comparison. The
  immutable table, when used, must match the pinned Dense
  bytes. In raw mode the verifier also checks that the table
  occurs in the executable. A code costs one byte and a
  scheduled node costs two three-byte reads. Their sum is
  logical payload, independent of cache traffic.
* The [byte filter](role-byte-guard.md) adds a partition on
  original unsigned IDs. The [payment replay](role-payment.md)
  recovers otherwise ambiguous two-key gaps. Filtered misses
  can lie between real endpoints. Only a fallback outside
  both extreme live IDs counts as an exterior miss. All zone
  counts, descriptor widths, setup accesses and payment fields
  are checked with exact JSON types.
* The [split refinement](role-residue.md) can remove a scalar
  comparison while preserving the credited rank. Separate
  counts price scalar probes and equality inferred from
  metadata. The first-stage partition remains fixed.

After replacing the verified lookup block with the older
predicted [Finger](role-lookup-replay.md) fields, compare each
receipt with the same historical job. Keep all differences
in the unordered Meeting membership count, the only accepted
change outside the new pricing fields and three duration fields.
Check each request individually before aggregating. Stream is
charged as a separate request even when it repeats a Marks price.

## Commands


From the root, use the same reference checksum as in the
[preceding audit](role-probe-replay.md). G26 selects Hull and
DenseHull. G28 selects the packed byte filter. The residual
model is a separate forecast until a corresponding worker and
manifest are frozen.

```sh
python3 -B -m unittest docs.vldb.test_role_projection_native
python3 -B -m docs.vldb.role_projection_native g26 "$campaign" "$finger" \
  --manifest "$campaign_sha256" \
  --reference-manifest aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674
```

Here `finger` is the original version 11 archive. Set `campaign`
to the **new** campaign directory, with the SHA-256 of its own
`index.json`. To inspect a raw directory omit its manifest flag.
For G28 use `g28` in place of `g26`. To avoid regeneration of the
Dense table set `--table` to the original pinned `dense.bin`.
The full table stays required even if the panel visits only a
small subset of its bytes.
