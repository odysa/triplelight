# Independently linking an original collection index

An external publication lock protects the staged bundle after freezing. To detect reassignment **before** freezing, also retain the collector's independently reported SHA-256 of the final private INDEX. Both digests must be trusted separately. The optional checker uses a raw-index freeze from `replay.py`. A packs-only freeze lacks the wrapper commitments.

Run the following at the holder after ordinary replay. `B` is the verified code directory. Keep `WITNESS` outside the closed evidence directory.

```sh
python3 -IB "$B/index_link.py" "$OUT" --repo "$REPO" --pin "$PIN" \
    --index-sha256 "$INDEX_SHA" --index "$RAW/INDEX" --witness "$WITNESS"
```

Use the following for public replay with the separate witness and both pre-recorded pins.

```sh
python3 -IB "$B/index_link.py" "$OUT" --repo "$REPO" --pin "$PIN" \
    --index-sha256 "$INDEX_SHA" --witness "$WITNESS"
python3 -IB "$B/test_index_link.py" "$REPO" -v
```

The expected 117 records comprise five global files and eight per slot. The JSON witness stores the permutation of those names as integer offsets, plus SHA-256 commitments to the 14 withheld logs. No original paths, UUIDs, queries or log text are copied. The checker derives the schedule and order hashes, reads global commitments from the lock, decodes the already-verified reports, reconstructs the sidecar status and residency hashes, and recreates the exact original INDEX bytes. Unregistered extra files or a different index format cause refusal. A failure to reconstruct this optional link must be disclosed if relying on the original collection digest.

This checks ledger association with the identified collection. It cannot independently derive a private boot UUID, verify discarded raw terms, demonstrate the executed policy or prove that the collector was honest. Exit 1 retains ordinary replay issues. Exit 2 rejects invalid evidence.
