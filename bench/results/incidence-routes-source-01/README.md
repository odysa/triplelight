# Restore the Linux wildcard-routing experiment

The [route study](../incidence-routes-01/README.md) measured a bundle of authenticated page probes, endpoint discovery and ordered merging of matching predicate streams. This packet restores the exact Python collector and the Rust build inputs needed for a fresh experiment. Both controls used the same executable within each API. The sweeps establish which options were assigned. They cannot isolate a benefit from merging alone or show that every query used the route.

## Verify the published evidence

From this directory, use CPython 3.12 or 3.14 with the standard library and the adjacent public releases. These commands run offline. They require no Rust toolchain, graph, server, private records or benchmark queries.

~~~sh
export PYTHON=python3.12
sh verify.sh --result ../incidence-routes-01/evidence
~~~

The verifier checks the packet and its public dependencies, reconstructs the collector in a fresh temporary directory and validates the published enrollment. It rejects six altered designs, checks the original wire and simulated campaign tests, and runs the collector's public replay and independent audit over all 10,632 positions. The [sibling analysis](../incidence-routes-01/README.md) supplies a separate interpretation of those records.

Use `--quick` for source, roster, result digest and enrollment checks only. Omit `--result` to work without the published results. Set `--results PATH` to point to the public `bench/results` directory when this packet is outside the repository. The two options take different paths.

## Keep a verified collector

~~~sh
umask 077
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
python3.12 -IBS -Werror restore.py "$work/collector"
~~~

The destination must be new. Alternatively, add `--stage "$work/collector"` to the verification command above. The restored directory contains 36 inputs and their original [manifest](collector/SHA256SUMS). Keep it unchanged. Python's `-IBS` flags isolate imports and avoid writing bytecode into the verified tree.

The [restorer](restore.py) strips the archival `.in` suffix from 30 original files. It reads six unchanged inputs from [the workload roster](../incidence-wd-01/evidence/eligibility.csv), [the secondary checker and registration](../wd-linux-crj-01/secondary), [the pair reference](../wd-hdt-pairs/registration.json) and [the witness registration and supplement](../wd-hdt-witness). The workload roster contains identities and hashes. Running new queries requires the original corpus and reference data. The mock paths and loopback addresses in the archived source are synthetic test inputs or protocol constants.

| Commitment | SHA-256 |
| --- | --- |
| Complete collector manifest | `28ef2e3d65f22dc0cb463e8811a2af42244fd9ee464656ad8348e49da18ec565` |
| Earlier bounded collector manifest | `6852e753811dfe0a5407c6eb74647ffe7bccda6824f1c4a2f689277a22667c24` |
| [Released result index](../incidence-routes-01/evidence/index.json) | `161f9becaf9c109693ab295397c01f81848d7d3616d2fb8be38b780a14c1b557` |
| Canonical released design | `f9a6347745c5230dddd551f8d0405399b8fa10d1ec80bff3c924ff5b01000b9e` |

## Recover the two worker targets

A local repository with public commit `1a9cd0b158a0b0382cad68015453cb54fe16a257` and its full Git objects is sufficient. The [existing Latin worker projection](../incidence-latin-tools-01/worker/README.md) first reconstructs 655 registered inputs and seven auxiliary files. A [30-path source delta](worker.patch) changes 18 paths and adds 12. Every resulting file must match [the 674-file manifest](worker.sha256). The extractor reads committed blobs and applies both patches to ordinary files under a new output directory. It leaves the checkout, references and index unchanged.

~~~sh
repo=$(cd ../../.. && pwd -P)
python3.12 -IBS -Werror projection.py extract "$repo" "$work/inputs"
python3.12 -IBS -Werror projection.py verify "$work/inputs"
~~~

The input files match their corresponding blobs in the historical staged tree `4795668c7cb30d8a0d44f9414743b8f55bfae06c`. This label need not resolve in a public checkout. The projection excludes unrelated development files. Source verification cannot establish how a historical executable was compiled.

For a fresh build on x86-64 Linux, install Git, Rust 1.100.0 and the GNU toolchain and populate the Cargo cache in advance. The script creates both directories, requires them to be absent and uses Cargo offline.

~~~sh
PYTHON=python3.12 sh build.sh "$repo" "$work/build-inputs" "$work/build"
cat "$work/build/binaries.sha256"
~~~

The two release targets are `wdbench-ids` and `triplelight`. [Methods and live enrollment](METHODS.md) explains the historical worker pins, the required prior and the difference between replaying public records and collecting new evidence.

The test template omits the original trailing blank line. Restoration appends its final LF byte before verifying the original test digest.
