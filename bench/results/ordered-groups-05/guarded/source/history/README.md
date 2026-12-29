# What failed before enrollment

The first release built and passed 22 focused tests. Its structure check failed. The [first patch](first.patch.gz) contains the exact 66,138 bytes of `intake.diff` after decompression, SHA-256 `f98353dd3f33285432aad777a90593eabecea6754412b33048bb9d8fd9557b06`. **No worker used that release.** Its binaries and source have separate commitments in [revision.tsv](revision.tsv).

Both revisions start at `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207` (#784). The first produced tree `758b307344f473e5352ab6c28618a285abd1cf25`. The [initial structure log](first-deslop.txt) shows three new `field-leak` findings. Test code read `Builder.result` at four sites and `Builder.weights` at one. The production guard read `MaskBuilder.part` directly.

```mermaid
flowchart LR
  subgraph First
    Tests --> result["Builder.result"]
    Tests --> weights["Builder.weights"]
    Guarded --> part["MaskBuilder.part"]
  end
  subgraph Measured
    Cases["Tests"] --> Checks["Builder packing and work assertions"]
    Guard["Guarded"] --> Policy["MaskBuilder.can_encode"]
    Hit["MaskBuilder.hit"] --> Policy
  end
```

The revised code puts the source bound and single-partition restriction in one policy. Test helpers ask the builder to check packing, multiplicities and work through `assert_same_packing`, `assert_single_run` and `assert_work`. Only `lanes.rs` and `lanes/mask_cases.rs` differ between the two patches. The allow file did not change. The revised build [passed the structure gate](measured-deslop.txt) with one existing finding. Its focused suite passed 22 tests, and the execution crate passed 769 with 15 ignored.

Only the [revised patch](../weighted.patch.gz), originally `intake02.diff`, produced the binaries bound into the campaign. The [source verifier](../patch.py) reconstructs both trees and both 612-file fingerprints. To check the structure result independently, run `ci/deslop.sh` inside a clean checkout of each patched revision with `deslop-please` 0.1.3 and the `rust-analyzer` component available. Keep this work outside measurement intervals.

## Conformance limitation

All three [separate W3C checks](conformance.tsv) on the revised build passed the 352-case floor. Each had **one failure in 353 tests**, `cast/cast-decimal`. The list of outcomes matched across configurations. A passing floor permits that failure. Those checks cannot establish activation of a particular route. The 12 synthetic ordered answers have separate strict Jena checks.

`raw_sha256` commits to each original result file. `outcomes_sha256` covers the ordered JSON array of `[suite, test, type, outcome]` arrays using Python `json.dumps(rows, separators=(",", ":"))`, UTF-8, no trailing newline. Raw conformance bodies and build logs are omitted. These commitments describe the recorded checks. Reproducing the W3C suite also requires the external RDF test data and the dependencies of `bench/w3c_sparql11.py`.
