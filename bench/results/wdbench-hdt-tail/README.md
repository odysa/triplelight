# Independent WDBench completion supplement

[Reproduction, architecture and scope](../../vldb/crj/reference/tail/README.md)

The original same-view reference union contains 1,080 cases. Seven of those did not complete in the initial paired comparison. For both the HTTP and ID log, 1,073 completed queries had independent answers before this study. The 138 remaining completions account for 656,254 solution rows. All match the new independent evaluation. This brings coverage to **1,211 of 1,211 completed queries**, or 1,211 of the original 2,658 attempts, with 8,880,047 rows in each log. See the [separate full-log rescorer](../../../docs/vldb/rescore.py). Each API is scored separately. Reaching agreement on a completed subset leaves the other 1,447 attempts unresolved for that run.

The supplement comprises 126 c2rpqs, eight paths, three multiple_bgps and one opts case. The earlier reference process recorded 96 ARQ deadlines and 42 client timeouts for these cases. The 18 previously answered controls all matched Jena. The two additional challenges are excluded from the 138. `c2rpqs/464` has 15,953 rows and `c2rpqs/526` has 1,193,507 rows including one occurrence of a single blank. The latter digest is meaningful only under the documented single-blank convention.

## Contents

| File | What it establishes |
| --- | --- |
| `registration.json` | Full dataset, index, graph mapping, source and individual query identities. Control, supplement and challenge membership |
| `projection.json` | Hashes and lengths of the derived tables. The 244,669,107 pairs include 277 fixed-object pairs for one predicate variable |
| `decode.json` | Distinct lookup stream of 1,853,717 term IDs and the resulting term stream |
| `answers.json` | Row totals and typed multiset digests. The blank challenge has a separate schema |
| `verified.json` | Implementation, compiler, logical program and result hashes of a fresh end-to-end replay |
| `development.jsonl` | Completed case records and failed boundaries from each successive solver invocation |

The attempt records store `[case, width, rows, elapsed_ms]`. Each start shares a lazy table cache across cases. For runs 01 through 08, process seconds and maximum resident bytes come from the host resource meter. The final replay did not record those process measurements. The attempt log is diagnostic. No controlled latency comparison follows from it.

## Negative results and corrections

* First extraction rejected missing Q719456. A fresh isolated ID preserves anchored zero-length matches. The second extraction succeeded.
* Attempts 01 and 02 were manually cancelled during `c2rpqs/142` and `c2rpqs/218` after 37 and 30 completed cases. The initial join order allowed a large unanchored intermediate. Attempt 03 stopped after 78 completions because the label validator rejected an underscore in `multiple_bgps/183`.
* Attempt 04 completed ten selected cases with a corrected validator and the closed-walk evaluation. Attempt 05 covered three initially deferred path diagonals with an independent strongly connected component pass. The first term conversion rejected a blank in the wide challenge. A partial conversion then checked the 18 Jena controls. The full conversions keep the blank result separate.
* Attempt 06 completed all 158 but spent 86,874 ms on `c2rpqs/137`. The eleven-case diagnostic 07 still took 57,344 ms for this case. Giving priority to bound links and intersecting repeated simple constraints reduced that diagnostic to 233 ms on 08. The plan and case order of 06, 08 and the full replay are identical. Three complete development answer files and the independent fresh replay have byte-identical SHA-256 values.
* An initial fixture expressed a parenthesized inverse below repetition outside the parser's supported grammar. Rewriting the fixture with the inverse outside the optional link preserved the intended relation. The grammar still rejects unsupported shapes.

All published evidence uses case labels and hashes. The input query texts, graph payloads, private plans and answer bindings are omitted.
