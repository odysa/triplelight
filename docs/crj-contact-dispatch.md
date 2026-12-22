# Did each measured worker run the requested reachability policy?

The [combined receipt](../bench/results/crj-contact/dispatch.json)
covers the first 48 public compressed archives under
`bench/results/crj-contact`, through the [Wide comparison](crj-contact-wide.md).
The set is explicit so future experiments can use the same directory.
Each digest covers the entire archive, including every refusal and retry.
The worker map records the measured revision, tree and SHA-256 of
the HTTP and embedded ID executables for each of 13 revisions.
A local comparison against all 26 retained release binaries passed.

## Dispatch evidence

| Instrumented requests | Count |
|---|---:|
| Requested policy, continued through the meeting operator | 28,746 |
| Requested policy, entire product certified early | 1,000 |
| Requested policy, admission or execution stopped at the memory limit | 144 |
| Memory limit without a policy witness | 376 |
| Timeout without a policy witness | 510 |
| Completed without endpoint factors | 2,400 |
| Known wrong mode, retained from the retirement campaign | 128 |
| Comparison plan without a contact policy | 1,456 |
| All instrumented requests | 34,760 |

Of the 29,890 observed contact policy tags, 29,746 accompany completed
requests. An early certificate can bypass the optional structure
under study. Even on a completed meeting request the requested
structure can decline. Use the structure-specific counters and
ablation report to assess uptake. An unobserved tag on an interrupted
request leaves the selected operator unknown.

The audit also checks 504 tagged weighted fixture results against
the enclosing plan. It inventories 3,334 named operator records,
including repeated controls across campaigns. A single graph
can contribute several records. Four additional masked controls were
refused before their first event when the 43,520-byte factor
reservation exceeded their cap by one byte. They have no policy
label. The individual campaign verifiers check the experiment
matrices, bags, prices and event sequences.

## Timing-only calls

There are 69,984 timed calls with dispatch instrumentation disabled.
Each has a separate completed instrumented counterpart on the same
source revision, binary, API, sweep, plan and question name.
Companions can support multiple repetitions. The test validates this
link, without asserting that an uninstrumented invocation emitted
a dispatch or repeated its companion's internal decisions.

```mermaid
flowchart LR
  subgraph Earlier
    R[Requested plan] --> E[Campaign-specific checks]
    B[Worker digests] --> E
  end
  subgraph Combined
    A[Frozen archives] --> C[Revision and API binary]
    A --> D[Observed labels and refusals]
    A --> T[Timing only]
    C --> I[Companion identity]
    D --> I
    T --> I
    I --> Q[Coverage receipt]
    D --> Q
  end
```

## Reproduce the check

```sh
python3 -B -m unittest discover -s bench/vldb/crj -p test_contact_dispatch.py
python3 -B bench/vldb/crj/contact_dispatch.py bench/results/crj-contact \
  | cmp - bench/results/crj-contact/dispatch.json
```

If the original release directories are available, append
`--binaries` followed by all 13 paths to the Python command.
Each path must contain `revision`, `tree`, `triplelight` and
`wdbench-ids`. Without this optional check the verifier compares
the recorded digests and metadata across archives. Recompiling
locally can produce different binary fingerprints.

The negative tests reject a mismatched or repeated policy tag,
a Wide record without its width, a wrong arm on a weighted input,
an unexplained omission and a missing companion. The negative
timing cases vary the API, sweep, policy and question independently.

## A rejected development build

A local integration check reused a target directory across worktrees.
The first weighted test for the wider ledger failed. Its query harness
contained the `contact-wide` test case while the linked operator did
not emit that policy's `thread_bits` field. It returned no weighted
dispatches where the test expected four. The executor-only binary
also listed the previous 395 tests. Its pass count is excluded.

Refreshing the modification times of tracked Rust inputs and rebuilding
the changed executor and harness yielded four dispatches and 402 listed
executor tests. The weighted test and the sixteen focused queue and
packing tests passed. A fresh target directory per revision avoids
this ambiguity. The measured transfer used a separate release binary.
Both interfaces emitted the wide policy and the expected width on
their eligible products. The audit above tracks requests where no
positive-closure dispatch can be verified separately.

| Local artifact | SHA-256 |
|---|---|
| Rejected query worker | `0318213509ed757c931be65127142cb50bb0567a1af06a27157c86b89c88c429` |
| Rebuilt query worker | `e96eae0735dd26c109ba1301fd730f16723b644c1924c44a525796bfee3db189` |
| Rebuilt executor unit worker | `97c7a1a0756ea2df35317586029182f7125f9f38b9f01d4e5393e0bf1cf61977` |

These fingerprints describe a local development check. Local paths,
toolchains and link order can affect them. Reproduce the logical
checks and dispatch identities independently of these hashes.
