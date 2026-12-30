# Strict RDF term checks across V5 and SEG

**All 2,808 successful responses were byte-identical to documents previously parsed and matched by Apache Jena.** The ten-arm comparison covered all 13 bounded variants of WDBench multiple BGP 155 and 158. Of 3,510 assigned calls, 78 diagnostics hit the memory limit and 624 dependent calls never ran. Both page-disabled arms (`off` and `inc_off`) failed every diagnostic under a 1,024 MiB query budget. The other eight arms matched 351 of 351 calls each. The acquisition remained incomplete.

| Cross-over | Assigned calls | Matched | Memory limit | Unissued | Rows checked |
| --- | ---: | ---: | ---: | ---: | ---: |
| V5 | 1,404 | 1,053 | 39 | 312 | 95,337 |
| SEG | 2,106 | 1,755 | 39 | 312 | 158,895 |
| **Total** | **3,510** | **2,808** | **78** | **624** | **254,232** |

The same calls by interface and by phase are shown below. Each split covers the entire experiment.

| Split | Assigned calls | Matched | Memory limit | Unissued | Rows checked |
| --- | ---: | ---: | ---: | ---: | ---: |
| Rust IDs | 1,170 | 936 | 26 | 208 | 84,744 |
| Rust owned | 1,170 | 936 | 26 | 208 | 84,744 |
| HTTP | 1,170 | 936 | 26 | 208 | 84,744 |
| Diagnostic | 390 | 312 | 78 | 0 | 28,248 |
| Timed | 3,120 | 2,496 | 0 | 624 | 225,984 |

Each combination of case, interface and arm had one diagnostic worker and two scheduled timing workers with four calls each. The second timing block reversed the first. Of 1,170 worker slots, 936 passed and 156 were blocked by failed diagnostics. All 2,184 pairs of successful timing workers within the same case, interface and block agreed on the exact body. These pairs reuse workers. The 254,232 checked rows include repeats, with only 12 distinct response bodies. Nonempty responses matched first access through x1 for 155 and x3 for 158. The 432 empty answers match both orientations.

The [earlier studies](prior/README.md) are preserved separately. Their 1,755 V5 sweep matches and 72 ten-arm pilot matches do not contribute to these counts. This packet reports correctness and coverage only.

## What Jena establishes

The two queries join incoming P106 and P106 or P106 and P279 edges at a common object, projecting all three terms. The test fixes LIMIT 127, samples five offsets per query and adds three posting-boundary cases. With no ORDER BY, the two checked physical orders need not exhaust the legal results.

1. Independent HDT and V5 receipts select both physical pages on the 1,253,567,798-triple image. The [rank and reduction proof](prior/README.md) explains how the 26 orientation pages survive in a 1,531-triple witness graph and which offsets change.
2. Apache Jena ARQ 5.4.0 previously evaluated both **complete patterns on that witness graph** and parsed all 26 reconstructed SPARQL Results JSON bodies. The [saved trace](prior/jena.tsv) binds both full witness results and every projected RDF node. All sampled terms are IRIs. The control tests distinguish RDF kinds and datatypes. These pages alone provide no positive coverage of literals or blank nodes.
3. This post hoc check recovered the original response bytes from compressed worker receipts. It verified every receipt against the acquisition chain and compared each successful body with the ARQ input, including all RDF node kinds and IRI strings. It also checked byte length, SHA-256, projected column order, row count, ordered row digest and multiplicity-preserving bag digest. A literal with the same spelling as an IRI fails even if both lexical row digests are unchanged.
4. The public replay retains one exact compressed frame per distinct successful body, linked to all calls through [commitments.tsv](commitments.tsv). It rechecks the decoded RDF terms and bytes against the saved trace. Association with all original workers depends on the pinned ledger and SHA-256. The optional custodian replay independently rejoins all original frames.

**Correction to the earlier packet.** Its README says raw worker bodies were absent. They were absent from the public projections, but the original closed directories contain losslessly compressed response pools. We also decoded the two earlier acquisitions and verified all 1,827 successful bodies against these same 12 documents. The historical packet is unchanged for reproducibility.

No full-image Jena join or full-image Jena OFFSET was attempted. The proof covers the bounded answers. It cannot establish performance, the correctness of all other result pages or the behavior of a different ordering.

## Reproduce

Run from this directory with Python 3.12 or 3.14. The self-contained check validates both manifests, reconstructs all schedules, verifies the Jena and rank receipts, recomputes [the summary](summary.json), and rejects 20 mutations here and 13 in the earlier packet. It needs no JVM, service or source graph.

```sh
PYTHON=python3.12 bash verify.sh
```

To rebuild the cross-over projection from the exact compressed public ledger, set `LEDGER` to its `observations.json.gz` file. Custodians can also set `CAPTURE` to the original closed directory with its `public`, `report` and `round` subdirectories. The custodian command additionally checks the underlying call report, batch, plan, graph receipts, final closure, worker receipt chain, request bytes and compressed results. The last command checks the two earlier closed directories when available.

```sh
bash verify.sh --archive "$LEDGER"
bash verify.sh --resident "$CAPTURE"
bash verify.sh --earlier "$MIX" "$DUAL"
```

An optional fresh ARQ run is documented [in the original standalone packet](prior/README.md). Run its commands inside `prior`. No JVM was launched for this extension.

## Reading the files

- [assignments.tsv](assignments.tsv) gives zero-based slot, interface, arm, block, case, worker pass bit and comma-separated call outcomes. Block 0 denotes diagnostics. Arms prefixed `inc_` use SEG. The other four use V5. `L` and `R` indicate first access through x1 and x3 respectively. `E` is the shared empty page. Each error or unissued call keeps its status.
- [commitments.tsv](commitments.tsv) contains case, orientation, rows, bytes and the body, ordered and bag digests in that order. A role describes a matching response order. It is insufficient to infer physical plan activation.
- [frames.tsv](frames.tsv) gives the original body digest and its base64-encoded zlib stream. It includes only successful response payloads from the comparison.
- [receipt.json](receipt.json) binds the plan, acquisition closure, software, graph files, shared dictionary, archive, independent call report and original audit totals. The archived source ledgers remain authoritative for timings, process and cache data.
