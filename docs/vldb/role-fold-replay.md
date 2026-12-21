# Independent audit of the four guard policies

The [forecast](role-fold.md) precedes the measured release. All four
arms run the same 46 panels and both path forms, with 24 jobs per
panel and path form. The [checker](role_fold_native.py) authenticates
the campaign against the G14 image and request inventory before
reading its results. It reconstructs every request from the original
weighted formula. Synthetic input images are bound to the independent
[build archive](role-guard-replay.md), including endianness, predicate,
partition and ordered selection.

```text
Before      one measured guard -> compare with ordered logical forecast
After       ordered forecast -> literal suffix and memory replay
            4 measured arms -> compare with every replay field
                             -> compare non-timing fields between arms
```

## Accepted differences

The four arms agree on mass, directional event counts, rounds, starts,
ends, meetings and identity credit. No attempt is dropped for failing
a limit. A failure rejects this complete campaign. The checker also
requires identical non-timing fields across the arms, with these
exceptions.

* The policy name and the explicit `fold` record identify the chosen
  rules. Check every registered field and require no overflow fallback.
* Narrowing can reduce the logical high-water mark and peak occupied
  or usable payload bytes for the direct and discovery tables.
* Folding can reduce explicit paying tests, total tests and tests that
  cost no advances. Every omitted test must come from reuse.
  Skipped identities never counted as tests.

All allowed changes to logical records, visits and fold counters must
match the exact independent forecast, including repeated owner probes.
The two table byte changes are checked only for direction. These are
payload charges and exclude hash metadata and allocator effects.
The time fields `ns`, `open_ns` and `prepare.ns` are not compared.
Event totals cannot prove equality of each actual event in order.

## Replay

The pinned forecast is `b9d2f05bf247f6e7f0f9724b6732d2b3828281b6`.
The worker source is `19ea09492d0bc2d21b74e728a04e0c09177d0d57`
and the binary SHA-256 is
`0cab90bee1bfbeca2bfe914ec526bbcabff0cb6f7640c97e6e49aa78cd9b2899`.
Supply the published index checksum for a complete compressed archive.

```sh
python3 -B -m unittest docs.vldb.test_role_fold docs.vldb.test_role_fold_native
python3 -B -m docs.vldb.role_fold_native "$archive" --manifest "$index"
```

For a local copy of the original folders omit `--manifest` and its
argument. This checks the original binary and both launch scripts by
content. Use `--builds-file` with a copy of `guard-builds.json.gz` if
the G14 build archive is elsewhere. The `--partial` option reports
completed jobs on an incomplete local snapshot. It never marks the
8,832-attempt comparison as complete.
