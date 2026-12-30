# Reproducing the route assignment

## Study boundary

The assignment uses one 1,253,567,798-triple SEG image and the 2,658 ranked WDBench queries. All four sweeps use the same order and original unsliced text. The order is IDs A, HTTP B, IDs B, HTTP A. IDs is the embedded Rust path with bounded result delivery. HTTP is a loopback server. Within each API the executable and data files remain fixed.

A uses ordinary SEG. B adds authenticated page probes, endpoint-domain discovery and merge routing for wildcard predicates. The historical treatment is `domain-merge` with tracing off. The legacy `pages=off` field disables query slicing. File probes belong to the separate treatment record. The Latin source ancestor supplies build inputs only. Its observations do not enter this comparison.

Count every assignment, including timeouts, refusals and interruptions, before restricting latency comparisons to paired verified completions. The reversed A/B order between APIs leaves order and machine-state effects possible. The file-cache request uses `POSIX_FADV_DONTNEED` with a residency check. Report residual pages and distinguish first requests from later requests. A cache request does not establish cold execution of a sweep.

## Build and input commitments

The worker projection starts with the [published Latin source bundle](../incidence-latin-tools-01/worker/README.md), verifies its manifest, applies the route delta to ordinary files and checks the resulting source inventory. It does not need either experimental tree object. Keep all build directories outside the repository.

| Artifact | SHA-256 |
| --- | --- |
| Latin worker bundle | `d0d7b7f4ca4bdbbef479f79b99032350f9c150e4116f6ec6be114f1bedde5fb0` |
| Route delta | `9c3b5b645e683f848a798635027b2a39a740a038f2c151132bacd3c890ce0211` |
| Projected input manifest | `2b57c0dc67a9da56636f1c8f91b87bba121cf59e5bee3683067ef44a02c1c665` |
| Historical wdbench-ids | `c64518d5e3a57d88e522bd7c629a24edc7dd2a59490b7d959349c9ca0e50ba37` |
| Historical triplelight | `6068d4c378dde17a4a5b97960c76704029b2e36a8d80d31c9c2a8916c9219545` |

The build script follows the Latin release configuration for the two required targets. Preserve its compiler versions, arguments and resulting hashes. A fresh build can produce different hashes. Always enroll the actual new hashes and disclose any difference. Never edit a historical receipt.

## Collect a new campaign

These steps require additional inputs. The public packet excludes the original raw work directory, graph, queries, primary answer file, certificates and executable files. Replaying the published data requires none of these.

Prepare a new bounded-v1 four-sweep baseline enrollment on Linux with the same original 29-file collector identified by `collector/origin.sha256.in`. The baseline must use the default controls, file-cache request, no query slicing, no owned API and no planned recycling. Supply its private directory as `PRIOR` and its audited plan digest as `PRIOR_PIN`. The route collector checks the baseline identity, host and boot, immutability of the exact SEG generation, query and reference paths, and the resource-limit executable. The historical public design alone cannot fill those requirements. Complete the baseline before the route sweeps and keep the same boot.

Provide an independently issued page certificate `PAGE` and node-role certificate `NODE` for this generation. Their trusted root and file digests must come from the issuer. The files must be regular single-link read-only inputs for the experiment, outside the data, kit, binary, prior and corpus trees. The public design records a 15,892,528-byte page certificate and a 1,260-byte node certificate covering 364,795,285 endpoints. The historical study excluded RDF 1.2 mode.

Use the restored collector `K`, release directory `RELEASE` and fresh output `OUT`. Use canonical absolute paths, no symlinks, private storage, and exclusive benchmark resources. The default controls include 60 seconds per request plus two seconds of grace, one query thread, 1,024 MiB each for query memory and cache, 12 GiB address space, and a maximum of 100,000 rows and 32 MiB per response. See the restored README for all safety and recovery checks. The example variant there illustrates another treatment. Use the following command to reproduce this assignment.

~~~sh
set -eu
umask 077
KIT_SHA=28ef2e3d65f22dc0cb463e8811a2af42244fd9ee464656ad8348e49da18ec565
collect_route() { python3.12 -IBS -Werror "$K/full.py" "$@"; }
collect_route freeze "$OUT" --kit-sha "$KIT_SHA" \
  --prior "$PRIOR" --prior-pin "$PRIOR_PIN" \
  --bin "$RELEASE" --ids-sha "$IDS_SHA" --http-sha "$HTTP_SHA" \
  --campaign paired --variant domain-merge \
  --page-mode probe --page-seal "$PAGE" --page-root "$ROOT_PIN" --page-sha "$PAGE_SHA" \
  --node-seal "$NODE" --node-sha "$NODE_SHA"
~~~

Store the returned plan digest independently as `PLAN`. Recreate the shell function if starting another session.

~~~sh
collect_route run "$OUT" --pin "$PLAN"
collect_route status "$OUT" --pin "$PLAN"
collect_route finish "$OUT" --pin "$PLAN"
~~~

Preserve failed and unissued positions. Never rerun a partial sweep. The original collector supports recovery after all workers exit and explicit closure of an abandoned suffix. Use the [archived instructions](collector/README.md.in) for those procedures and for export. Only release a separately checked public export. Keep the raw enrollment and logs local.
