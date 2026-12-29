# When does a smaller directory save time?

The [compact image](../slim-directories-01/billion/README.md) saves
385,256,902 bytes on 1,253,567,798 mapped Wikidata triples. It opened
sooner in Rust and over HTTP. Most query comparisons went the other way.

![Cold readiness improved by 34.6 to 35.4 percent. Total request time rose in 15 of 16 comparisons without range reuse and 14 of 16 with reuse.](overview.svg)

The panels contain **36 original WDBench queries** and **280 derived
counts**. A count returns one integer. A successful count does not
establish that the engine can return all bindings under the same row or
memory limit. The panels overlap in 26 patterns. The two columns in the
lower chart share stock controls.

## Three separate experiments

| Experiment | Scope | Outcome |
|---|---|---|
| [Default statistics](startup/README.md) | 45,504 planned calls | The first embedded stock process reached the 12 GiB limit and was killed before readiness. No calls ran. |
| [Read-only without statistics](acquisition/README.md) | 144 processes in 36 services | All 45,504 calls matched the [independent references](panel/README.md). No timeouts. |
| [Instrumented replay](activation/README.md) | First block, two compact arms, 2,528 additional calls | Every answer matched. Range reuse was active. On the count panel no request read fewer POS bytes. |

The successful campaign used a different opening path. These observations
do not isolate the cause of the startup failure. Instrumentation ran
separately from the timing comparison.

## What the clocks measure

Rust materializes owned RDF terms. HTTP includes a fresh loopback connection
and body receipt. Each cell pairs six blocks with identical query order
between arms. The figure uses the geometric mean of their ratios of summed
request times. Readiness uses the third of six ordered observations. Cold
starts followed a verified file-cache reset. A reopened process inherited
cache state from the preceding process. Both ran a fresh pass and a repeat.

S uses the stock reader and V5 image. O changes both the reader and image.
R also enables range reuse. The second column compares R to S.
[Direct R versus O comparisons](acquisition/RESULTS.md) isolate the reuse
switch and include latency percentiles, paired losses, service memory,
throughput and the sensitivity of results to block order.

For a user who opens once and runs two passes, startup can outweigh a
query regression. On cold HTTP count processes, compact offsets raised
lifecycle throughput from 76.11 to 82.26 requests/s. On reopening it fell
from 96.10 to 90.28. The same compact arm took more query time on all
four HTTP count passes.

One count accounts for 6.969 of the 6.976 extra seconds when summing O
minus S across all 13,440 count requests per arm. This retrospective
[influence calculation](summary.txt) combines different clocks. It helps
choose the next diagnostic. It does not remove the request, change the
primary comparison or establish a cause.

## Replay

Run these commands here with CPython 3.12 or 3.14.

```bash
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 bash verify.sh
```

The replay rebuilds the figure and checks all three releases. See the
[source ledger](source/README.md) for the additional verification against
historical Git objects in a full clone. The public checks cover the
redacted records. They cannot recover the private workload, check raw
response bodies or independently measure the original machine.
