# Compatibility controls for A12 and A17

This is a regression check on the two training dumps and five synthetic fixtures.
A12 was built from `cf80d0ff52162db3c066bb58c07ac4a44ed69d44`.
A17 was built from `3f7a5115acb4ab2262f22d36f65f45526170d7e8`.
The A17 index and standalone driver also ship in `d361b21a519863f1a3cf8f343242fcd265bf2715`.

For every row of [digests.csv](digests.csv), the columns are graph, policy
and the SHA-256 of both byte-for-byte identical images in separate builds.
The default has no environment overrides. The other three policies use
`TL_SUCCINCT_BUILD=fused`, `TL_SUCCINCT_SEEK=pair`, and signed or priced
slices with the indicated maximum number of rows. No newer experimental
switches were enabled. Each pair of build logs records the declared sizes.
The individual graph CSVs come from the A17 priced-256 driver. It compared
all emitted IDs with independent sorted references, and all operation
calls and answer counts match the A12 priced-256 archive. This test does
not assert equal latency, untested graphs, or compatibility with subsequent
experimental images.

Run the offline audit with `python3 bench/vldb/unified/succinct/parity.py`.
To regenerate all images, add `--data DATA --output NEW` with the original
Git objects and pilot dumps under `DATA/l4-pilot-{ontology,citations}/rows.bin`.
To check a standalone driver, add `--driver BINARY`. This bypasses Git history
and checks every candidate image against the same 28 digests.
