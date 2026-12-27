# Inspect the joins a SPARQL query ran

TripleLight chooses some access paths during execution, when it sees input
bindings and index counts. EXPLAIN executes the query once and reports the
observed basic graph pattern (BGP) steps. Use it for read-only diagnostics.
It discards query answers and returns plain text with the join strategy,
pattern order, access paths, available estimates, actual row counts, and
observed time. Timings include trace overhead. The report also records list
intersections when execution reaches that operator. It does not give a
separate breakdown for each filter, path, aggregate or sort.

## Rust

```rust
use triplelight::embedded::Database;
use triplelight::exec::Entailment;

let db = Database::in_memory();
let report = db.explain("SELECT * WHERE { ?s ?p ?o }", Entailment::Simple)?;
println!("{report}");
# Ok::<(), triplelight::embedded::DatabaseError>(())
```

`ReadSnapshot::explain` uses the same pinned view and statistics selection
as its query method. Use the same lightweight or dataset executor entry
point as the query you want to diagnose.

## CLI

```sh
triplelight explain data.nt 'SELECT * WHERE { ?s ?p ?o }'
```

The input rules are shared with `query`. Add `--entailment=rdfs` to use the
RDFS query view. The output goes to stdout, and a query error produces a
nonzero exit and a diagnostic on stderr.

## HTTP

Send a raw SPARQL query to `POST /explain` on either server mode.

```sh
curl --data-binary 'SELECT * WHERE { ?s ?p ?o }' \
  -H 'Content-Type: application/sparql-query' \
  http://127.0.0.1:7878/explain
```

Specify `?entailment=simple` or `?entailment=rdfs` to override the server's
default. The endpoint uses the same graph scope and execution options as
the HTTP query handler, including the configured query timeout. Syntax,
unsupported feature, storage, and timeout errors return 400, 501, 500,
and 503 respectively. The response includes a truncation
notice if the trace exceeds 256 KiB, and an empty-plan notice if no BGP
was traced. The text is intended for people and may change between versions.

## How to tell which intersection ran

For a star query, selecting a packed intersection does not guarantee that
storage can execute it. The following three-list count asks for a packed
reader on a backend that declines the request.

```text
physical intersection request=packed selected=Packed reason=Forced prices=none arms=3 output=count reader=declined next=caller
physical fallback operator=tail-count kernel=scan-seek matches=1
```

Read the first line from left to right.

| Field | What it means |
|---|---|
| `request` | The experimental `TL_REPR_INTERSECT` setting. An unset or unrecognized value leaves the choice to storage. |
| `selected` and `reason` | The planner's choice. `cursor` and `packed` force a choice. `auto` can use a cost estimate for two through eight lists. |
| `prices=none` | The planner has no complete, usable cost comparison. When present, the two scores are model units. |
| `reader` | `accepted` means the reader returned a result. `skipped` means the planner chose a cursor. `declined` means the reader returned control without a result. |

`next=caller` leaves the next step open. The `matches` field counts
local intersections. A later join or aggregate can change the final row
count. A separate `physical fallback`
line confirms that the ordinary scan-and-seek count completed. A query can
take another path before reaching this operator. A missing line gives no
evidence about which kernel ran.

Set the controls before starting the process. The detailed `TL_REPR_LOG`
file requests input profiles even for a forced choice. Leave it unset when
measuring how many profile requests the planner can skip.
[The controlled examples](../bench/results/intersection-choices-01/README.md)
include cases where changing the matching subjects leaves the count unchanged.
