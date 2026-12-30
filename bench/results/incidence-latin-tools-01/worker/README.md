# Reconstruct the four-arm worker sources

This directory is self-contained given a local TripleLight repository with public commit `1a9cd0b158a0b0382cad68015453cb54fe16a257` (tree `05532428a7784a589dce15c719c1dff4d002b24a`). Other studies can refer to this bundle by the SHA-256 of its own `SHA256SUMS`. No measured executable, graph or historical checkout is needed for source verification.

## Provenance

The collector recorded tree label `b0c7652b516b9849fc7a10ed20bdb91364f18807`. It was a staged experiment. It need not resolve to a public Git object. The source projection covers exactly the files registered by the historical deployment, plus seven pinned data files used by Rust include macros. **It cannot establish the entire staged Git tree or the provenance of a historical binary.**

| Commitment | SHA-256 |
|---|---|
| [655 registered files](sources.sha256) | `5e0df2530d7b9c0dcec6f5a319c66040d01f64d75a2777727b9191c0fc9cd8c4` |
| [Seven auxiliary inputs](includes.sha256) | `2dee29604e7d7fbc87195dbe5060e92f3bd0cb174abcebd9be5e5d7d52346727` |
| [67-path build delta](worker.patch) | `800f28c0b0e7bc5d5d40f70ea605dc823e681da72775cbda7860ed399d6d2b1a` |
| Original deployment JSON, after reconstruction | `7f99aebb4ad2fb57e8e6a7f3e5b2f3efb3886f58a16c05e701364791986ff8d7` |

[deployment.json](deployment.json) retains the three Linux executable digests, build log digest, witness paths and historical tree label. The original canonical JSON adds the path-to-digest mapping in `sources.sha256` as `sources`, sorts keys, removes JSON whitespace and ends with LF. `restore.py check` verifies the resulting deployment commitment. The seven auxiliary hashes come from the source snapshot and are checked separately. They were outside the original registration.

The registered set includes root manifests, both locks, the Rust toolchain file, and Rust sources and manifests under `src`, `crates`, `vendor/tiny_http` and `bench/vldb/wdbench/src` with the WDBench manifest. Only the three named worker targets are in scope. Packaging files and the third-party TLS example fixtures are excluded. The patch includes experimental changes outside the selected query paths because those files were registered too. Apply only to the isolated projection. Never apply it to a current development tree.

## Verify or extract, without compilation

Set `BUNDLE` to this directory, `REPO` to the repository root, and `WORK` to a private physical directory outside both. Use Python 3.12 or 3.14 and Git with full local objects. Choose new destinations for each extraction.

```sh
export PYTHON=python3.12
sh "$BUNDLE/verify.sh"
sh "$BUNDLE/verify.sh" --repo "$REPO"
"$PYTHON" -IBS -Werror "$BUNDLE/restore.py" extract "$REPO" "$WORK/check-inputs"
"$PYTHON" -IBS -Werror "$BUNDLE/restore.py" verify "$WORK/check-inputs"
```

The second command reads blob objects without checking out a branch and runs `git apply --no-index` on temporary files. The last two keep an equivalent copy. Verification requires a closed inventory and rejects modified, missing, extra or linked files. The input tree must stay free of build products.

## Build on x86-64 Linux

Use a clean build environment, rustup with Rust 1.100.0, the default GNU target, a C toolchain, sha256sum and a prepopulated Cargo cache for both lockfiles. The helper uses two jobs, separate targets from the source directory, offline locked release builds and no extra Rust flags. Set no custom Cargo profiles, wrappers or target overrides.

```sh
sh "$BUNDLE/build.sh" "$REPO" "$WORK/source" "$WORK/build"
```

The two build commands select `server,incidence` for `triplelight`, then `owned,incidence` for `wdbench-ids` and `wdbench-owned`. Keep `build/build.log`, `build/binaries.sha256` and the three files under `build/target/release`. Toolchain details, absolute paths, dependency caches and the build environment can affect new hashes. Each new deployment must commit to its own binaries and log.

After an experiment has issued a deployment using the same schema, run

```sh
"$PYTHON" -IBS -Werror "$BUNDLE/restore.py" check-run "$DEPLOYMENT"
```

The printed digest binds the fresh deployment. The check requires exactly the historical source map, tree label and witness paths. It checks the executable and log fields for shape only. The collector must compute those hashes directly, compare binaries again at launch and check actual dispatch independently.
