# WDBench answer recovery

Can an engine return a correct answer that a benchmark cannot verify? We revisited two obstacles separately. Some rows link several blank nodes, so their labels must be reconciled across the full answer. Other answers exceed the original row and byte limits.

Both studies used the mapped WDBench graph of 1,253,567,798 triples. The same pinned native build served HTTP and embedded Rust. **All historical results and denominators remain unchanged.** These are selected verification experiments. They do not estimate workload coverage, latency or a causal effect of a policy.

<!-- results -->
### Blank labels shared across rows

All 6 comparisons passed. The 3 reference answers contain 74,231 rows, including 85 with blank nodes. 7 rows link multiple distinct blanks. The sum of within-answer label counts is 87.

| Interface | Complete | Whole-answer bijections | Independent rechecks |
|---|---:|---:|---:|
| Embedded Rust | 3 | 3 | 3 |
| HTTP | 3 | 3 | 3 |

### Enlarged response budgets

| Requested policy | Embedded verified | Embedded deadline | HTTP verified | HTTP deadline |
|---|---:|---:|---:|---:|
| Baseline | 1 | 1 | 1 | 1 |
| Meeting | 2 | 0 | 2 | 0 |

6 of 8 attempts verified. The verified responses total 6,194,014 rows and 967,782,394 payload bytes, counting repeated answers across arms.
<!-- end results -->

The two deadlines were on the same input under baseline. The supervisor recorded cleanup for both. Neither attempt produced a final worker ledger. One returned a successful HTTP status before the deadline. A header or partial body receives no credit. The evidence does not identify which stage consumed the remaining time.

## Experimental boundaries

The native runs used fresh processes, a 1 GiB query budget, a 6 GiB cache and a 12 GiB worker memory ceiling with swap disabled. A separate 1 GiB client handled responses. Startup had its own 300-second allowance. Source, executable and six mapped-store file checksums were checked before and after each native panel. The mapped view applies 55 fixed substitutions to the source dictionary. Repeated inputs across policies and interfaces remain separate observations.

**Coupled blanks.** The three original requests had fit the earlier size limits. The earlier checker could not handle two distinct blanks in one row. The new study retained 100,000 rows, 32 MiB, a 60-second query timeout and two seconds of client grace. The two baseline interfaces and the independent reader each passed three preliminary controls. These controls have no place in the six comparisons. The independent reader ran Apache Jena ARQ 4.3.2 with hdt-jena 3.0.10 over the mapped HDT. The collector checked the HDT and reverse index directly against registered hashes. The earlier index receipt was unavailable. Complete answer comparison ran after transport.

**Enlarged budgets.** Two original requests with frozen independent HDT references were each attempted on both interfaces under both policy settings. The four-arm sequence reversed for the second input. Each attempt allowed 1,250,000 rows, 512 MiB of response bytes and 128 MiB of compressed sorting scratch. A 180-second absolute deadline included submission, transfer, verification and supervisor observation, with no verification grace. Six complete replies each exceeded both ordinary response caps. Four of those replies contained a single distinct blank label. Only the enlarged study used the restricted single-label checker. Requesting the meeting policy does not establish which physical operator executed.

## Whole-answer check

The comparison preserves projection names, unbound positions, exact lexical values and annotations, repeated labels, and duplicate row counts. Label scope is one entire answer. Two identical spellings in different responses carry no shared identity.

The original private audit checked a canonical digest and an explicit global bijection. This release adds a separate algorithm in `bags.py`. The packer reapplied it to every retained pair. It compared actual row multisets under a single renaming, with no reliance on digest equality for that decision.

1. Split off rows containing no blanks. Their multisets must agree exactly.
2. Enumerate orders of the distinct rows that contain multiple blank labels. For each order, assign consecutive labels on first occurrence. Encode every row touching these labels, including rows containing only one of them, with its original frequency. Keep the lexicographically least sorted encoding.
3. A remaining label never shares a row with another label. Its signature is the multiset of its rows with that label replaced by one placeholder. Sort these signatures. Tied labels are exchangeable.
4. Align the two canonical label orders. Check that the mapping is bijective and that applying it to every original row preserves the entire multiset.

A valid renaming permutes the distinct multi-label rows. Corresponding orders encounter labels in corresponding positions, giving identical candidate encodings. The one-label signatures are invariant as well. Conversely, a successful final check supplies a witness. The implementation declines above six distinct multi-label rows in one answer or twelve million candidate cell visits. A limit is inconclusive. Sorting and parsing still require memory outside that logical bound.

## Offline reproduction

Use Python 3.10 or newer from this directory. No external packages, network, graph or engines are required.

```sh
python3 -IB verify.py
python3 -IB test_recovery.py
sha256sum -c SHA256SUMS
```

`verify.py` authenticates the aggregate evidence against its frozen digest, checks the budgets, controls and outcome counts, and regenerates the results block above. The joint histogram retains the pairing of successes and deadlines across settings without publishing input identities. The tests include small exhaustive renamings, repeated and unbound terms, inconsistent global aliases, structural limits, missing failures and altered receipts.

### Provenance and optional custodial replay

The coupled archive commitment covers the registered study, independent receipt, two worker receipts, original comparison reports and paired-body manifests. Each reader's group commitment covers all three complete canonical multisets in registered order. Projections, row counts, label counts and framed row frequencies are included. The enlarged archive commitment authenticates the entire private checksum inventory. Its two group commitments fold expected and observed typed summaries in matching scheduled order over the six verified slots. Both deadlines remain in the separate outcome census.

Custodians can repeat the direct comparisons with `python3 -IB check_bodies.py`. Supply nine length-prefixed private response bodies on standard input. Use the registered input order, then independent, embedded and HTTP within each input. Prefix each complete UTF-8 JSON payload with its byte length as an unsigned eight-byte big-endian integer. The checker loads one bounded document at a time and emits only an aggregate decision. Allow memory for JSON expansion.

To authenticate the private provenance inventory independently, run `python3 -IB check_bodies.py --custody`. Use the same length prefixes for eight original receipt files on standard input. Supply the study registration, independent evidence, then the embedded and HTTP evidence sets in that order. Each set consists of its worker evidence, comparison report and paired-body manifest. Pass the original bytes without reformatting.

For the enlarged study, `python3 -IB check_archive.py` takes the sealed private archive directory as its sole argument. It authenticates the inventory and checks the original query-budget decisions, recorded settings, supervisor records, verified summaries and missing final ledgers. Large response bodies were streamed and discarded. Their original parsing cannot be repeated from these receipts alone.

The public files contain aggregates and whole-group commitments. They support arithmetic replay and tests of the algorithms. Rechecking the actual private inputs requires the corresponding evidence. A checksum alone gives no guarantee that a producer executed a particular request.
