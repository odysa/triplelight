# Recreate the HTTPS path-return trials

The historical fan and nested graphs used one-letter URN namespace identifiers.
These registrations replace them with HTTPS IRIs so the data and queries can pass
a strict parser check. The measurements come from three fresh acquisitions.
Keep each new pair separate from its predecessor and from the other pairs.
The [result replay](../path-union-https-01/) covers the measured calls.

| Pair | Source of the original driver | Changed profile | Triples | Queries | Graph bytes before → after | All assigned requests |
|---|---|---|---:|---:|---:|---:|
| KG | [Gabow](../path-union-gabow-01/kit/) | fan | 663,220 | 8 | 36,477,100 → 76,270,300 | 2,208 |
| GH | [Age, H variant](../path-union-age-trial-01/) | nested | 799,930 | 42 | 37,596,695 → 85,592,495 | 2,984 |
| GE | [Age, E variant](../path-union-age-trial-01/) | nested | 799,930 | 42 | 37,596,695 → 85,592,495 | 2,984 |

## Exact differences

Each `<urn:x:` becomes `<https://example.org/arm/x/` with `x=u` in fan and
`x=a,b` in nested. The suffix, including later colons, stays byte-identical.
The distinct prefixes preserve lexical order and add 20 bytes per term. Every
changed triple gains 60 bytes. Query strings and ordered expected IRIs change
as well. The guard triple still sorts before the nested components.

[The transformation](restore.py) edits the generator, graph and case pins,
input-size tests and documentation. The nested witness checks the renamed guard
triple. Its negative test now mutates the first of two complete rows so truncation
cannot cause a false pass. No other files change except the checksum lists.
The stress and ordinary fixtures stay byte-identical. Every plan digest changes
because it includes the entire driver inventory.

All three drivers retain their original version strings because those seed the
request order. The alternatives, arm order, counters, admission rules, budgets,
worker scripts, scoring logic and program hashes stay fixed. The original nested
forecasts remain frozen, including the eight misses per historical nested study
on `shortcut` and its swapped query. The [later explanation](../path-union-age-trial-01/endpoint/)
does not enter registration. Longer terms can change storage, response sizes
and latency even with identical graph structure.

## Verify offline

From this directory use CPython 3.12 or 3.14 with the standard library.
The required inputs are the two original result directories linked above.
If the HTTPS result packet is installed, replay also cross-checks its three
registration, acquisition and report bindings and all nine pairs of plan hashes.
Pass `--results DIR` for a different directory containing them.

```sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh --tests
```

Verification checks both sets of driver inventories, regenerates all nine plans
and all graph and case digests, and rederives the nested forecasts from positive
walks. It reverses the HTTPS substitution on complete rows and recovers both
original fixture digests. Substituting just the earlier driver inventory and
fixture digests into each revised portable plan must recover the exact original
portable plan. The optional `--tests` also exercises each restored driver's suite.

[Registration commitments](registrations.json) include the private plan,
registration, acquisition and report digests. Portable plans replace executable
paths with relative names and retain every program digest. The private paths,
binaries and captures are unnecessary for this comparison. The private digests
are links to the measurement archive and cannot establish binary provenance
or elapsed time on their own.

## Restore or run independently

```sh
work=$(mktemp -d)
python3.12 -IBS -Werror restore.py --out "$work/drivers"
```

Each new `KG`, `GH` and `GE` subdirectory contains the exact runnable kit with
its own README and `SHA256SUMS`. For new native measurements use the pinned
[K/G](../path-union-gabow-source-01/) and [G/H/E](../path-union-age-source-01/)
source exports. Choose separate binaries, use `K-to-G.diff`, `G-to-H.diff` or
`G-to-E.diff` respectively and follow the restored instructions. Register each
pair in a new private directory before launch and keep its own seals, failures
and reports. A local registration with different paths will have a new digest.
