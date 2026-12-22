# Independent lengths confirm 330 of 333 product answers

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[333 original bodies] --> B[Two derived COUNT arms per body]
    B --> C[25 earlier independent references]
  end
  subgraph After
    D[Same sealed native responses] --> E[Reproduce original reports byte for byte]
    F[Independent subject scan] --> G[Add 305 lengths after checking 24 overlaps]
    E --> H[Compare canonical typed integer and true width]
    G --> H
    H --> I[330 confirmed candidate answers]
    H --> J[Three pairs agree without an exact reference]
  end
```

## What changed

The [separate registration](product-reference.md) fixed the
reference sources and width classes before inspecting native
results. The [replay](../../bench/results/wd-product-reference/checks.json)
used the same 666 product attempts as the
[original capture](product-results.md). Both original reports,
the private archive commitments and the normalized attempt
digests match. No new execution contributes to this comparison.

| Arm | Registered | Reference matches | Storage errors | No independent exact value |
| --- | ---: | ---: | ---: | ---: |
| Ordinary | 227 | 226 | 1 | 0 |
| Wide | 227 | 227 | 0 | 0 |
| Direct | 106 | 101 | 2 | 3 |
| Guarded | 106 | 103 | 0 | 3 |

All 327 jointly completed pairs with an exact reference matched
it on both arms. Three more jointly completed pairs produced
equal answers without an independent exact reference. Every
storage error fell in a width class above 64 bits. For these
three requests the candidate produced the exact 81-bit product
of independent patterns and the exact 75-bit and 93-bit guarded
products. The single reference that needs the full unsigned
64-bit range matched in both settings. The ordinary policy
did not emit an overflow marker, so these observations identify
the affected widths without establishing an error cause from
the status code alone.

The 276 historical joint memory refusals describe original
SELECTs. Their derived counts can be small to deliver regardless
of their integer magnitude. Keep their historical status and
the original 2,658-query denominator. The three previously
unverified guarded pairs remain explicitly classified as such
at this reference stage. A later independent scan can be
reported separately.

## Reproduce

Follow the [recheck procedure](product-reference.md#rechecking-the-original-captures)
with the original archives. Compare both independently reduced
files against the published bytes. The test also verifies
that the same traces and raw archives were used after extension
and checks that each subgroup partition sums to its panel.

```sh
cmp "$OUT/checks.json" bench/results/wd-product-reference/checks.json
python3 -B -m unittest docs.vldb.test_product_confirmation
```
