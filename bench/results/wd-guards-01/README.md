# WDBench empty-proof diagnostics

The combined guard returned independently verified empty answers for `multiple_bgps/171` and `multiple_bgps/139` in both builds and through both interfaces. Star alone resolved the first case. Guarded self-loop alone resolved the second. Switching from off to both changed only those two answer outcomes and their two projected trace signatures.

This is a **post-selected diagnostic**. The [reference-limits panel](../../vldb/wdbench/paired_cases/reference-limits.json) contains eleven queries that reached the stock IDs memory limit and have isolated V3 reference bags of at most 100,000 rows. Four reference bags are empty. These results provide no held-out coverage estimate or timing comparison.

## Outcomes

Each cell in the four policy columns counts V3 matches out of eleven per interface. IDs and HTTP agreed on every slot, including failures and projected traces. The final two columns count all 88 slots per build across four guard settings and two interfaces.

| Worker build | Off | Star | Loop | Both | Typed matches | Memory limits |
|---|---:|---:|---:|---:|---:|---:|
| W5 | 6 | 7 | 7 | 8 | 56 | 32 |
| J71 | 9 | 10 | 10 | 11 | 80 | 8 |

Every setting omitted from a case's matching set reached `memory_limit`. All completed answers matched the reference row count, canonical typed bag digest and isolated blank count. Neither build recorded a typed dispute. The two individual settings recover different cases, so changing from star alone to loop alone both gains and loses a match.

| Public ID | V3 rows | W5 matching settings | J71 matching settings | Recorded observation |
|---|---:|---|---|---|
| multiple_bgps/171 | 0 | star, both | star, both | Empty star |
| c2rpqs/273 | 1,445 | all | all | No plan marker |
| paths/201 | 92 | all | all | Closed components |
| multiple_bgps/139 | 0 | loop, both | loop, both | Exhausted diagonal |
| c2rpqs/6 | 0 | all | all | No plan marker |
| c2rpqs/462 | 21 | none | all | J71 paid-pivot chain |
| c2rpqs/217 | 183 | all | all | Chain plan without metered policy evidence |
| paths/128 | 276 | none | all | W5 unbound CRJ batch, J71 paid-pivot chain |
| c2rpqs/464 | 15,953 | all | all | Path factor |
| c2rpqs/176 | 1,134 | none | all | J71 anchor product |
| c2rpqs/152 | 0 | all | all | No plan marker |

## Recorded work

The individually enabled and combined settings have identical proof records for each target across builds and interfaces.

- The star stage reported zero output. Its trace carries no seek count. The checker never assigns it zero seeks or an estimated cost.
- The loop stage counted one predicate slice, loaded and examined all 2,807,145 rows and found zero diagonal hits. It reported zero skips and zero companion seeks, with 98,328 bytes reserved. A zero seek count here accompanies a complete scan.
- Each of the eight J71 settings recorded the same physical work for each of the three additional matches. The paid-pivot chains at `c2rpqs/462` and `paths/128` reported respectively 410 and 3,022 work units, including 92 and 575 seeks and 134 and 1,170 probes. The accepted SELECT product at `c2rpqs/176` reported two components, two passes, 240 witnesses, 490 counts, 252 leaf IDs and 9,072 cells. The product and chain counters have different units. These records do not measure physical disk reads.

The three additional matches appear in every J71 setting, including off. The comparison spans two distinct engine lineages and cannot identify the effect of a single implementation change. No frontier handoff marker appeared. Missing markers leave unsuccessful attempts unobserved.

## Protocol and scope

The four settings omit `TL_CRJ_DISJOINT` or set it to `1`, `loop-guards`, or `star-loop-guards`. The combined selector checks the whole BGP for equal subject and object slots. A possible diagonal goes to the guarded loop proof. Other shapes go to the star proof. A missed or refused proof returns to ordinary evaluation.

All runs used the W5 collector and requested the same settings apart from the disjoint switch and worker identity. The requests included paid-pivots, anchor product, automatic SIP, frontier anchor, meeting CRJ, bit support and bridge, component closure and both path factors. `--crj-select` was omitted. Requested policy names alone do not establish engine support or execution. Every invocation used `--trace-plan` on the registered panel. No timing claims follow from this diagnostic.

The holder review checked one boot and kernel, the derived-55-v1 store manifest, 1,253,567,798 triples, four Rayon threads, a 1 GiB query budget, a 6 GiB cache, a 12 GiB no-swap worker cgroup, a 60 s deadline with 2 s grace, and caps of 100,000 rows and 32 MiB.

- The collector and W5 worker source revision is `80fe024ce7040b604d891c54dc11c0b102fc2a1c`.
- J71 is a **fixed historical comparison arm** at `d1dd66a25170a949b6aad2061579ca38a2b835fb`, from experimental revision `83eafe4243f60b9a3620b5d4ee3261bd68a6db89`. The J71 experimental engine branch had **seven deslop findings** including a membership handoff tangle, three field leaks, one shallow physical module and two wide directories. J71 is excluded from the merge proposal. This evidence adds no engine code or deslop allowances.

## Offline replay

From the repository root, run these Python 3.10+ commands. The verifier uses only the standard library and [evidence.json](evidence.json). The tests also check the existing registration.

```sh
V=bench/vldb/wdbench/guard_replay
python3 -B "$V/verify.py"
python3 -B -m unittest discover -s "$V" -p test_guard_replay.py
```

The verifier checks the frozen file, source and archive commitments, all sixteen run rosters, typed outcomes, refusals, trace signatures, successful stage markers and recorded work bounds. It prints all six pairwise policy contrasts for each build after checking interface agreement, plus each matched setting across builds.

Each observation stores status, a typed commitment or null, and a signature into the shared trace dictionary. Typed commitments contain row count, canonical bag SHA-256 and isolated blank count. The release omits query text, RDF terms, raw plans, machine identifiers, worker logs and request clocks. SHA-256 commitments identify withheld files. Public replay checks their recorded identities and the released projection. Independent graph evaluation, source-to-binary verification and raw worker replay require the corresponding original materials.

A holder with the two frozen private audit reports and both result roots can compare the extracted bytes directly.

```sh
python3 -B "$V/capture.py" "$W5_AUDIT" "$JOINT_AUDIT" "$W5_ROOT" "$J71_ROOT" \
  | cmp - bench/results/wd-guards-01/evidence.json
```

The extractor verifies the two audit digests and the five archived files per run before releasing any projected output. The tests run without either private report.
