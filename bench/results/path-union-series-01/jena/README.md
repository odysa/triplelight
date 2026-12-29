# Positive path alternatives and strict Apache Jena replay

These are answer checks for the synthetic `union-return-342-v1` profiles. Registration 02 is the strict comparison. Registration 01 remains available as a rejected input and a compatibility check. No timing, speedup or general SPARQL conformance inference is made here.

## Results for registration 02

| Profile | Scale | Triples | Strict ARQ cases | Direct native comparisons | Unordered slices | Memory refusals | Native calls |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small | 1 | 835 | 27/27 | 2,312 | 16 | 0 | 2,328 |
| Expanded | 8 | 6,547 | 27/27 | 2,312 | 16 | 0 | 2,328 |
| Control | 1 | 49,161 | 18/18 | 128 | 16 | 0 | 144 |
| Pressure | 1 | 49,161 | 18/18 | 110 | 16 | 18 | 144 |

All 4,926 returned bodies match the independent model and the registered TripleLight ordering rules. Of these, 4,862 agree directly with Jena on bags or the explicit ordered sequence. The other 64 are legal slices with **different sub-bags**. The 18 remaining requests failed at 1 MiB. S (stock), U (inactive patch) and P (packed) each refused three pressure templates on both HTTP and embedded IDs. C (compact) completed all six. The 64 MiB control completed every request. A refusal always counts as a missing answer. `answer_gate` allows recorded pressure refusals, `all_correct` requires zero exceptions, and `strict_answer_gate` adds strict parser mode to `answer_gate`. See `evidence/02/native.json` for the exceptions and counts split by API, arm and pass.

The two LIMIT 2 OFFSET 1 queries lack ORDER BY. Any two distinct terms in the corresponding five-term unsliced answer extend to a legal permutation. Jena chose `[a,v]` for both. TripleLight chose `[m,u]` and `[u,v]` in arm order. The verifier requires these registered TripleLight sequences independently. Jena also returned other legal orders for full bags. A fresh JVM repeat of all 27 small cases had no observed change in normalized row sequence. This observation gives no ordering guarantee.

## Evidence and model

Apache Jena 5.4.0 runs in a fresh JDK 21 JVM per panel. The adapter uses strict ARQ, SPARQL 1.1 SELECT syntax, strict RIOT N-Triples with checking enabled, a same-term model, a 60-second execution timeout and a 600-second process watchdog. Only graph and query bytes enter the Java input directory. The corrected study had zero RIOT warnings, query exceptions or timeouts. The standard SLF4J messages about a missing provider are retained. Control and pressure present identical input to separate Jena processes. Their memory limits apply only to TripleLight.

`model.py` parses the fixed graph alphabet independently. Boolean Warshall within weak components starts with actual edges for positive-length reachability. It handles the identity domain separately, composes the sequence relation, reverses the inverse arm, and preserves VALUES duplicates and join multiplicity. It checks the generator's per-start search and derives the arm order independently. This is a model of these pinned templates. Named RDF terms compare by kind and exact spelling. A unary unordered blank-node bag has a bijection exactly when its multiset of incidence counts agrees. Sequences use first-occurrence renaming within each result. The blank join returns one named row and blank multiplicities `[1,1,2]`. Unbound, literal, malformed, additional or duplicate fields fail the restricted result contract.

Registration 01 used `urn:u:`. Warning-fatal RIOT rejected the first IRI with code 61, `SCHEME_PATTERN_MATCH_FAILED`. The first wrapper also raised `IndexError` when reading the short ledger. `evidence/01/startup.json.gz` preserves that failure, the raw Java evidence and original source pins. Fresh runs with typed graph-abort records blocked 27, 27 and 18 queries on the three distinct graphs. The separate `legacy` mode permits only that exact warning on this namespace. It counted 2,492, 19,628 and 147,483 warnings and produced compatible answers across the same 4,944 native requests, including the same 18 refusals. The two memory profiles share one compatibility reference. None of these runs passed warning-fatal ingest.

Registration 02 replaced the prefix everywhere with `https://example.org/union/`. The replay checks that inverting the substitution recovers the original graph and cases hashes for every profile. The corrected native captures and strict Jena runs were collected anew. The two registrations remain separate throughout.

## Offline checks

Run from this folder with CPython 3.12. The saved evidence replay uses only the standard library. Verify the manifest against a trusted copy of its digest first.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror replay.py | cmp - summary.json
```

`*.answers.json.gz` contains every scheduled call in order, body hashes, exact synthetic bodies encoded in base64, and private worker sample and log commitments. The remaining compressed Jena packets contain the original ledger, standard error, runtime and input commitments, and exact response text. An empty bodies directory is reconstructed for a blocked graph. The verifier checks each raw response digest after extraction. No archive source is executed. The original adapter is regenerated by reversing two known source substitutions in the shipped code. The tests cover all 512 directed graphs on three vertices, every ordered pair in the slice domain, blank-node substitutions, malformed terms, timeout status, body drift, worker omissions and altered assignments.

Extract one corrected capture into a new directory and see each case result with the following commands.

```sh
python3.12 -IBS -Werror replay.py --extract evidence/02/small-01.json.gz NEW_RECEIPTS
python3.12 -IBS -Werror verify.py NEW_RECEIPTS --mode strict --scale 1 --pressure 0
python3.12 -IBS -Werror replay.py --restore-original NEW_ORIGINAL_KIT
```

For fresh Jena runs supply a local JDK home and Maven cache matching `runtime.sha256`. Use new output directories. The flags `--scale 8` and `--scale 1 --pressure 32768` select the other graph families. The runner checks all 39 jar files and both JDK launcher pins before and after each run. `--allow-other-jdk21` permits a recorded JDK substitution for portability. The launcher digests do not attest the full JDK or host environment.

```sh
python3.12 -IBS -Werror capture.py NEW_RUN --mode strict --scale 1 \
  --jdk-home "$JAVA_HOME" --repository "$HOME/.m2/repository"
python3.12 -IBS -Werror verify.py NEW_RUN/receipts --mode strict --scale 1 --pressure 0
```

For a raw TripleLight capture use the matching profile's pinned plan hash from `evidence/02/plans.json` or a separately trusted fresh registration. Provide the plan directory containing `plan.json`, `graph.nt` and `cases.json` and the run directory containing the worker sessions.

```sh
python3.12 -IBS -Werror triplelight.py --plan "$PLAN_DIR" --pin "$PLAN_SHA256" \
  --output "$RUN_DIR" --jena NEW_RECEIPTS --export NEW_ANSWERS.json.gz
```

The raw checker revalidates the registered graph, template set, order, arm selection, worker receipts, sample and log commitments, embedded row counts and response bytes. Its portable projection omits host details, private paths, clocks and execution logs. Offline projection checks cannot prove the origin of a private capture or independently recover omitted fields. Retain the original campaign checks for activation, resource accounting and timing.
