# Portable receipt map

This supplements [the 100M relation study](../unified-scale-01/README.md).
The [registered driver](../../vldb/unified/trial/field.md) ran once on
its retained ordered input. It used the same boot, four CPU inventory,
driver hashes, transfer receipts, platform and protocol as the primary
run. The whole-run tarball includes the extra inventory, 13 host and
launch records and 158 driver records. The inventory lists ten more
files by length and SHA-256 alone, five images and five scratch files.
Neither their bytes nor the projected dataset are in this packet.

| Object | SHA-256 |
|---|---|
| Private tarball | `345106207391c9437566073f9bec2cff40958cba3cd827086c2d4e8d149186c6` |
| Extra inventory | `17d8b2afc449fb38b1509a17bba92b5aed31e85494bd639c56695c5a4844fc1b` |
| Expanded [receipt map](receipts.json.gz) | `96950ecec4e5c13efb9a465e6c0722c5a0bc838d42e6075a0e9ea5abdaccdda2` |

The map keys are the original member names. Values preserve UTF-8 text,
including empty streams. `extra/trace` is lowercase hex for the 128
original bytes. In `kernel` the machine name becomes `$HOST`. No
other field changes. The inventory retains the pre-redaction hashes.
The expanded SHA-256 is the replay identity because gzip output can
vary between encoders.

A holder of the private archive can check the publication from the
repository root with the standard library. The publisher rejects
changed input before reading any member and never extracts tar paths.

```sh
python3 -B -m bench.vldb.unified.stream_audit.archive "$private_tar" /tmp/replay-extra.json.gz
gzip -dc /tmp/replay-extra.json.gz > /tmp/replay-extra.json
gzip -dc bench/results/unified-stream-01/receipts.json.gz | cmp - /tmp/replay-extra.json
```
