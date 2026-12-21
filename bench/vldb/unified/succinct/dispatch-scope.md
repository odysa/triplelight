# Scope of the A52 directional benchmark failure

The `local-pos` and `local-spo` modes in research revision `8b2b7ade9`
select a subset of `Detachment`. The original lookup used each variant's
enum discriminant as the image ordinal. That rule required the entire
enum in declaration order. Subsets violate this precondition even if
every candidate represents the right answers.

```text
Before
    CLI image list → ordered opened images → lookup by enum declaration position
    local arms       Ternary Free Local0 Toll64 Local64
    actual slots        0      2     5      3      6        (invalid for five files)
After 22da57d64
    CLI arm and image list → unique arm position → opened image at that position
    local arms       Ternary Free Local0 Toll64 Local64
    actual slots        0      1     2      3      4
```

Discard the entire [first attempt](results/local-a52-first/). It reached
only seven primer records in the GO POS driver. The seventh record
requested Free and read Local0. The two files had the same SHA-256 on
GO, masking the error. The next request panicked at slot five. No
other local campaign ran before the correction. Keep the aborted
receipts and error for diagnosis. Use only the [new run](results/local-a52/)
for this comparison. The same builder and sweep binaries produced the
same GO images again. The replacement driver changed. It resolves each
arm once per batch before starting any query timers. The citation
replay exercises distinct Free and Local0 images.

| Scope | Measured source | Disposition |
|---|---|---|
| Published #543, #553, #577 | `9287b89f9`, `910b9a4d9`, `103f27da2` | Identical driver source and 54 directional CSVs across releases |
| A4, A7, A8-64 | `7d2fc03b6`, `0a47a2abe`, `00dba0d9a` | Single base relation, no expanded image vector |
| A8, A9, A12, A13 | `e2382cfa9`, `daa6cb109`, `cf80d0ff5`, `a2302a042` | Direct slots for 16, 64 and 256 |
| A15, A16 | `83265be25`, `a9831e6f3` | Three explicit slots |
| First A17 | `04f625164` | [Excluded](results/frontier/a17-unbalanced/) for uneven rotations, independently of image binding |
| Second A17 | `c70006f25` | Corrected rotations, three explicit slots |
| A19, A25 | `7dc845864`, `5e5559023` | Four explicit slots |
| A40–A44 | `7b13ad096`, `9db458602`, `c8cfa7d06`, `60d51df43`, `fc1bc4a52` | Five explicit slots |
| A47, A49 | `1073723a9`, `2adb4a220` | Both complete five-variant enums in declaration order |
| First A52 | `8b2b7ade9` | Excluded, wrong slot then out of range |
| Corrected A52 | `22da57d64` | Driver bound to each ordered arm list |

Construction, scalar checks, projection transport and full-order sweep
experiments use other drivers. The defect concerns directional labels
in `reverse_bench.rs`. Previous publications retain the separate
A17 exclusion. No prior claim needs amendment on account of the A52
dispatch error.

## Reproduction and boundaries

Run `python3 -B dispatch_audit.py` in this directory, then
`python3 -B local_panel.py --graph ontology` and repeat with `citations`.
The [archived receipt](results/dispatch-scope.json) pins source and trace
digests. The first command tests every archived directional CSV against
the saved arm lists, ordered rotations, aggregate answers by group,
and expected failure shapes. There are 172,110 matching records in 102
files including primers and smoke runs. The five excluded files contain
7,800 A17 records and seven A52 records. Record counts describe coverage,
not a recommendation to pool these heterogeneous experiments.

To independently reconstruct the source side, use
`python3 -B dispatch_audit.py --extract` in a checkout with the original
research commits **and** the three release commits available. This
rebuilds the receipt by extracting the Rust arm and slot mappings
for the historical driver dialects and comparing the first 54 traces
across the releases. Squashed commits alone lack the research revision
history. The offline check uses the stored source mappings. Replaying
a driver also requires the pinned production adapter and pilot inputs.
The audit checks a specific class of mislabeling. It cannot establish
the historical binary provenance from CSV alone, recover cold cache
state, or certify other aspects of benchmark validity.
