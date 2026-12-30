# How much inverse information does an ordered join page need?

An RDF index can keep the block containing an occurrence while omitting
its exact slot. In these fixtures the outer owner of many pages is public.
Returning the correct **inner subject** still requires recovering a prefix
sum of choices hidden by the omitted positions.

[Proofs and scope](THEORY.md) · [Finite certificates](CERTIFICATES.md) ·
[Verification and evidence](EVIDENCE.md)

## What the experiment shows

For a synthetic block with 4,096 independent binary choices and 16,384
outer slots, one 80-byte summary must serve every page start. Allow an
arbitrary summary and charge one probe for an actual outer slot or one
exact single-key posting operation.

* **At least six probes** are needed for some input and page. This holds
  for any fixed page length from 1 through 4,096. It also holds on the
  positive-degree self-join under its separate observation rules.
* **At most 32 probes** suffice with the packed group-count decoder.
  It uses at most two additional advice reads. The optimum between the
  bounds is open.
* Storing the same 640 bits as **predetermined individual inverse digits**
  instead gives an exact worst case of 3,456 probes. If the constructor
  chooses the digit locations from the data, those choices must also be
  charged.

On a much smaller 64-slot block, one byte buys a four-probe upper bound
versus eight for fixed digits. A two-byte count layout can still require
two probes, while two bytes of raw signals settle the whole input.
Rounding and workload choice matter.

These are logical reads and payload sizes on integer-coded RDF data.
No engine timings or production speedups are inferred. The result
requires a specified physical order. Unordered SPARQL permits other
orders. Each scalar probe must be simulable by inspecting at
most one signal coordinate. A summary of arbitrarily many signals
cannot be treated as one such read merely because it returns one bit.

## Three different questions

| Request | Result under scalar probes |
|---|---|
| All weighted page starts, one shared index | The RDF family embeds systematic bit-vector rank, with matching upper and lower space orders. |
| One prescribed sum-revealing page | With 4,096 signals and seven advice bits, at least 985 probes are needed. Thirteen bits can store the requested sum directly. |
| Full terms when all addresses are public | With n signals, s advice bits and page length L, the exact worst case is L−⌊Ls/n⌋ for every 1≤L≤n and 0≤s≤n. |

For context, systematic rank and select indexing already has established
space–probe lower bounds. See Alexander Golynski,
[Optimal lower bounds for rank and select indexes](https://www.sciencedirect.com/science/article/pii/S0304397507005312)
and [his thesis](https://cs.uwaterloo.ca/~imunro/Golynski.pdf).
The asymptotic rank tradeoff is background. This kit studies its
realization through RDF join terms, the observable inverse coordinates,
finite bounds, and how the answer changes with the query family. It makes
no priority claim.

## Reproduce

Run from this directory with a standard-library Python 3.12 or 3.14.
Each invocation verifies the SHA-256 inventory, executes the exact
certificates and checks, and compares the generated JSON with the
included outputs. The scripts need no network, engine, downloaded graph
or writable output directory.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
```

With a suitable default interpreter, `sh verify.sh` suffices.
To inspect just the finite six-probe proof, run
`python3 -B -S scripts/discount.py`. The optional floating-point search
is separate from verification.
