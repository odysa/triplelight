# Verify one captured SELECT response

Run `python3 bench/vldb/verify_select.py FILE` on a complete, uncompressed,
UTF-8 SPARQL JSON response body. Use `-` for standard input. Confirm the
transport status and completeness separately. For a timed HTTP request,
save its byte count and wire SHA-256 and compare both with the receipt.
Do this work outside the timed run. Piping verification directly from a
server can slow its response through backpressure.

The verifier computes the exact [current typed digest](run_queries.py) for
accepted SELECT answers. It sorts projection names, represents unbound
positions as JSON nulls, preserves duplicate bindings, and compares lexical
values, datatypes and language tags exactly. The default is an unordered bag.
Use `--ordered` only when the row order is deterministic and part of the
comparison. Match both the row count and the digest against a trusted
answer for the same query, graph and ordering policy.

For large captured files with compact IRI bindings, the optional
[Rust verifier](iri_verify/README.md) uses the same typed digest and
replays other JSON shapes through this verifier.

## Example

Run from the checkout root with Python 3.10 or newer. This synthetic
example generates 795,970 distinct IRIs in reverse order. Its expected
digest uses ascending canonical row bytes. No database is required.

```bash
set -o pipefail
python3 - <<'PY' | python3 bench/vldb/verify_select.py - --expect 795970 aef359815c816ede4ca8fd5e2db0cbe6a3f329687d117930b08ff3a3b635b8e4
import json
print('{"head":{"vars":["s"]},"results":{"bindings":[', end='')
for i in reversed(range(795970)):
    iri = f'https://e.test/department/00017/university/003/undergraduate/{i:07d}'
    row = {'s': {'value': iri, 'type': 'uri'}}
    print(json.dumps(row, separators=(',', ':')), end=',' if i else '')
print(']}}', end='')
PY

python3 bench/vldb/test_verify_select.py
```

## Scope and limits

The input must contain exactly one JSON document with `head.vars` and
`results.bindings`. Optional header links and version metadata, and the
legacy result flags `ordered` and `distinct`, do not change the digest.
The verifier checks term fields for URIs and literals, including an optional
datatype or language. It does not validate the IRI or language grammar.
Blank-node identity, quoted triples and directional literals need separate
comparison rules.

Three inclusive limits can be changed on the command line. Values are
positive integers below 2⁶³.

| Option | Default | Scope |
| --- | ---: | --- |
| `--max-rows` | 2,000,000 | All bindings including duplicates and empty bindings |
| `--max-bytes` | 536,870,912 | Input bytes including whitespace |
| `--scratch-bytes` | 134,217,728 | Peak live compressed file bytes including overlap during merges |

The decoder reads at most 32 KiB per refill. Each JSON header object,
binding object or member name is limited to 128 KiB of raw UTF-8, with at
most 1,024 columns. A repeated complete binding can reuse the previous
object. The sort estimates 2 MiB per batch including row and bookkeeping
space. Sorted runs store equal rows once with a count. Four-way merges
bound open readers and compact runs as they accumulate. Even with a
signed 64-bit row count the sorter needs at most 32 levels. Every copy
still contributes to the hash. If the header arrives after the bindings,
the verifier replays a private compressed row file under the same cap.

These bounds control the working data. Process RSS also includes Python,
decoded objects, buffers and allocator overhead. Filesystem metadata and
block rounding add to disk use. Choose a private disk-backed `TMPDIR` with
headroom. Scratch files contain answers. The temporary directory is
removed on normal completion and handled errors. A forced process kill
may require cleanup.

## Receipts

A complete answer emits a JSON object with `typed` as `[rows, sha256]`,
`ordered`, `bytes`, `wire_sha256`, `spill_bytes_peak` and `status`.
A failed check never emits a digest for a partial answer. No response
fragments appear in diagnostics. Limits and validation apply as input is
consumed, so a limit can be reached before later invalid data is seen.

| Exit | Status | Meaning |
| ---: | --- | --- |
| 0 | `computed` | Complete answer without a supplied expectation |
| 0 | `match` | Row count and typed digest both agree with `--expect ROWS SHA256` |
| 1 | `mismatch` | Complete answer differs in count or typed digest |
| 2 | `invalid_answer` | Invalid UTF-8, malformed or truncated JSON, trailing content, duplicate keys, or unexpected SELECT structure |
| 2 | `unsupported_bnode`, `unsupported_term` | Blank node, quoted triple or directional literal |
| 2 | `oversized_record`, `oversized_columns` | Record or column bound was exceeded |
| 2 | `oversized_rows`, `oversized_bytes`, `scratch_limit` | A configurable budget was exceeded |
| 2 | `io_error` | The input or a scratch operation failed |

Invalid command-line arguments print usage to standard error and exit 2.
