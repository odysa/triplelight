# Embedded Rust API

Use `triplelight::embedded::Database` to run queries in your application. The native persistent
store runs on Linux and macOS. The repository pins Rust 1.100.0. Add TripleLight to `Cargo.toml`
and open a database directory, or use `Database::in_memory()` for a temporary graph.

```toml
[dependencies]
triplelight = { git = "https://github.com/odysa/triplelight" }
```

```rust
use triplelight::embedded::{Database, DatabaseError};
use triplelight::exec::QueryResult;

fn main() -> Result<(), DatabaseError> {
    let db = Database::open("./example.triplelight")?;
    db.update("INSERT DATA { <urn:alice> <urn:knows> <urn:bob> }")?;
    let read = db.read();
    let result = read.query("ASK { <urn:alice> <urn:knows> <urn:bob> }")?;
    assert!(matches!(result, QueryResult::Boolean(true)));
    Ok(())
}
```

## Choosing a result format

A call to `db.read()` pins a consistent snapshot across queries, updates and compactions.
Keep that view when working with stored IDs. See the [Rust API](../../src/embedded.rs).

| You need | Call | What is returned |
| --- | --- | --- |
| Owned RDF terms | `db.query(text)` or `read.query(text)` | Rows, a Boolean or a graph |
| Compact SELECT rows | `read.query_ids(text)` | IDs for use with this snapshot |
| SELECT or ASK as JSON | `db.query_json(text)` | A complete SPARQL Results JSON string |
| JSON to a file or socket | `db.query_json_to_writer(text, &mut out)` | Writes the result in windows for ID rows |

Use `read.serialize_ids(&ids)` with `QueryResult::Ids(ids)`. To decode selected stored IDs,
`read.with_terms` passes the input position and term to a callback in any order. Computed
terms belong to `ids.scratch`. IDs can change across snapshots. Keep RDF terms for comparisons
across databases or generations.

Embedded queries materialize the answer before output. The JSON writer avoids building a second
complete string for ID rows. Query failure before output leaves the writer untouched. Discard
partial output on any write or decoding error.

## Limiting a query

Use `query_with_limits` or `query_ids_with_limits` on a read snapshot to request cancellation,
a deadline or a memory budget. The following example gives one query five seconds and a 64 MiB
working-memory budget.

```rust
use std::time::Duration;
use triplelight::embedded::{Database, DatabaseError};
use triplelight::exec::{Entailment, Interrupt, MemoryBudget, QueryLimits, QueryResult};

fn count(db: &Database) -> Result<QueryResult, DatabaseError> {
    let interrupt = Interrupt::with_timeout(Duration::from_secs(5));
    let memory = MemoryBudget::new(64 * 1024 * 1024);
    let limits = QueryLimits { interrupt: Some(&interrupt), memory: Some(&memory) };
    db.read().query_with_limits(
        "SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }",
        Entailment::Simple,
        limits,
    )
}
```

The executor checks for interruption periodically. Another thread can call `interrupt.cancel()`.
The [budget](../../crates/triplelight-exec/src/limits/mod.rs) covers estimated working memory in
participating operators. Process memory also includes caches and other allocations.
Use `MemoryBudget::spilling(bytes)` to let eligible operators write runs under
`TRIPLELIGHT_SCRATCH_DIR` or the system temporary directory. An interruption or resource
refusal returns an error without a partial result.

## Loading and updating data

- For a new store, pass `DatabaseOptions { initial: Some(path), ..Default::default() }` to
  `Database::open_with`. The path is a `PathBuf` naming an N-Triples source.
- Use `db.load(path)` for an atomic import into an open database. It parses the full input in memory.
  N-Triples and Turtle load into the default graph. N-Quads and TriG also accept IRI-named graphs.
- Use `db.update(text)` for a SPARQL Update request. Operations commit together. Persistent commits
  sync the write-ahead log before returning. `db.compact()` creates a new base generation.
- To run SPARQL `LOAD`, call `Database::update_with_loader`. The resolver returns all triples from
  one document per source IRI. Resolution happens in request order before the writer lock.
  Failure skips a `LOAD SILENT` operation or aborts the entire request for ordinary `LOAD`.

Share one `Database` across threads, for example with `Arc<Database>`. An embedded disk handle takes
an exclusive advisory lock. Leave the store's `LOCK` file in place. Multiple read-only servers can
[share an existing store](../persistence.md#the-store-directory) while no writer has it open.
In-memory databases have no directory or lock.

## Async

With the `async` feature, `triplelight::async_embedded` offers the same database as an async API that works on any
executor (tokio, async-std, smol or your own). It doesn't depend on any runtime.

```toml
[dependencies]
triplelight = { git = "https://github.com/odysa/triplelight", features = ["async"] }
```

```rust
use triplelight::async_embedded::Database;
use triplelight::embedded::DatabaseError;

async fn query_example() -> Result<String, DatabaseError> {
    let db = Database::open("./example.db").await?;
    db.update("INSERT DATA { <urn:alice> <urn:knows> <urn:bob> }").await?;
    let read = db.read().await?;
    read.query_json("ASK { <urn:alice> <urn:knows> <urn:bob> }").await
}
```

Each call runs on a worker thread and returns its result through an
[AsyncBand](https://github.com/apache/asyncband) oneshot. Clones share a limit of
`min(cores, 8)` simultaneous calls per database. Adjust it with `Database::with_concurrency(n)`.
Dropping a waiting future cancels it. An update that has already started may still commit.

Wrap an existing handle with `Database::from_sync` and call `as_sync` for operations outside the
async API. The WebAssembly build uses the in-memory synchronous API.

## Bulk disk build

`triplelight build-disk source.nt new-directory` creates an immutable snapshot for
`triplelight query new-directory 'ASK { ?s ?p ?o }' --disk`. For a writable database,
initialize a separate store with `Database::open_with`.

The default N-Triples build uses scratch files and keeps four orders. `--parallel-load=N` defaults
to available cores. Set it to 1 for serial ingestion. Regular files can use up to eight parsing
workers within the build budget. Pipes use one reader. Index construction runs up to N workers
with one job per retained order. Turtle builds use memory and keep all six orders.

`--build-memory-mb=N` guides strategy and run-buffer sizing. Caches, concurrent operations,
file buffers and allocator overhead also consume memory. Allow separate disk space for scratch.
See [building a base](../persistence.md#building-a-base) for the six-order path and
`--build-external`.
