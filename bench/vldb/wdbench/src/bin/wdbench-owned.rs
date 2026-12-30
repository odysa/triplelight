//! Persistent SELECT worker for the public API returning owned RDF terms.
//! The engine clock includes term materialization and consuming every row.
//! Validation and transport follow that clock, inside the supervisor's wall deadline.
use std::error::Error;
use std::hint::black_box;
use std::io::{self, BufRead, Write};
use std::time::{Duration, Instant};

use triplelight::exec::{
    Interrupt, MemoryBudget, Options, QueryErrorKind, QueryResult, query_with, results,
};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

struct Limits {
    timeout: Duration,
    memory_bytes: u64,
    max_rows: usize,
    max_bytes: usize,
}

fn status(kind: QueryErrorKind) -> &'static str {
    match kind {
        QueryErrorKind::Timeout => "timeout",
        QueryErrorKind::ResourceLimit => "memory_limit",
        QueryErrorKind::Unsupported => "unsupported",
        QueryErrorKind::Syntax => "syntax",
        QueryErrorKind::Storage => "storage_error",
        QueryErrorKind::Cancelled | QueryErrorKind::GraphState => "error",
    }
}

fn execute(
    snapshot: &impl Snapshot,
    text: &str,
    limits: &Limits,
    output: &mut impl Write,
) -> io::Result<()> {
    let budget = MemoryBudget::spilling(limits.memory_bytes);
    let interrupt = Interrupt::with_timeout(limits.timeout);
    let options = Options {
        raw_ids: false,
        interrupt: Some(&interrupt),
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let started = Instant::now();
    let result = query_with(snapshot, text, &options);
    let (answer, rows) = match &result {
        Ok(answer @ QueryResult::Solutions { rows, .. }) => (answer, rows),
        other => {
            let kind = other
                .as_ref()
                .err()
                .map_or("unexpected_result", |e| status(e.kind));
            return writeln!(output, "{kind} {} 0 0", started.elapsed().as_nanos());
        }
    };
    let count = rows.len();
    if count > limits.max_rows {
        return writeln!(
            output,
            "oversized_rows {} {count} 0",
            started.elapsed().as_nanos()
        );
    }
    for row in rows {
        black_box(row.as_slice());
    }
    let ns = started.elapsed().as_nanos();
    // Public owned serialization materializes one string. max_bytes caps
    // accepted bodies. The worker cgroup also covers temporary allocations.
    let (_, body) = results::serialize(answer);
    if body.len() > limits.max_bytes {
        return writeln!(output, "oversized_bytes {ns} {count} 0");
    }
    writeln!(output, "ok {ns} {count} {}", body.len())?;
    output.write_all(body.as_bytes())
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [
        _,
        protocol,
        base,
        cache,
        timeout,
        memory,
        max_rows,
        max_bytes,
    ] = args.as_slice()
    else {
        return Err("usage: wdbench-owned owned-v1 BASE CACHE_MIB TIMEOUT_SECONDS MEMORY_MIB MAX_ROWS MAX_BYTES".into());
    };
    if protocol != "owned-v1" {
        return Err("expected owned-v1".into());
    }
    let limits = Limits {
        timeout: Duration::try_from_secs_f64(timeout.parse()?)?,
        memory_bytes: memory
            .parse::<u64>()?
            .checked_mul(1 << 20)
            .ok_or("invalid memory limit")?,
        max_rows: max_rows.parse()?,
        max_bytes: max_bytes.parse()?,
    };
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    #[cfg(not(all(unix, feature = "incidence")))]
    if std::env::var_os("TL_SEGMENT_STORE").is_some() {
        return Err("TL_SEGMENT_STORE needs a Unix incidence build".into());
    }
    #[cfg(all(unix, feature = "incidence"))]
    if let Some(snapshot) = triplelight::storage::IncidenceSnapshot::open_if_requested(base)? {
        return serve(snapshot, limits);
    }
    serve(DiskSnapshot::open(base)?, limits)
}

fn serve(snapshot: impl Snapshot, limits: Limits) -> Result<(), Box<dyn Error>> {
    let mut output = io::stdout().lock();
    writeln!(output, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for line in io::stdin().lock().lines() {
        execute(&snapshot, &line?, &limits, &mut output)?;
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::MemorySnapshot;

    fn sample(query: &str, max_rows: usize, max_bytes: usize) -> (String, usize, String) {
        let db = MemorySnapshot::from_ntriples("<urn:s> <urn:p> <urn:o> .".as_bytes()).unwrap();
        let limits = Limits {
            timeout: Duration::from_secs(10),
            memory_bytes: 64 << 20,
            max_rows,
            max_bytes,
        };
        let mut bytes = Vec::new();
        execute(&db, query, &limits, &mut bytes).unwrap();
        let frame = String::from_utf8(bytes).unwrap();
        let (header, body) = frame.split_once('\n').unwrap();
        let fields = header.split_whitespace().collect::<Vec<_>>();
        assert_eq!(fields.len(), 4);
        assert!(fields[1].parse::<u64>().is_ok());
        assert_eq!(body.len(), fields[3].parse().unwrap());
        if fields[0] == "ok" {
            let opt = Options {
                raw_ids: true,
                ..Default::default()
            };
            let QueryResult::Ids(ids) = query_with(&db, query, &opt).unwrap() else {
                panic!()
            };
            assert_eq!(body, results::serialize_ids(&ids, &db).unwrap());
        } else {
            assert!(body.is_empty());
        }
        (fields[0].into(), fields[2].parse().unwrap(), body.into())
    }

    #[test]
    fn preserves_owned_literals_unbound_cells_and_multiplicity() {
        let query = r#"SELECT * WHERE { VALUES (?x ?y ?u) {
              (<urn:s> "café"@fr UNDEF) (<urn:s> "café"@fr UNDEF)
              (<urn:o> "7"^^<http://www.w3.org/2001/XMLSchema#integer> UNDEF) } }"#;
        let (status, count, body) = sample(query, 3, 4096);
        assert_eq!((status.as_str(), count), ("ok", 3));
        assert_eq!(body.matches("café").count(), 2);
        assert_eq!(body.matches("xml:lang").count(), 2);
        assert!(body.contains("#integer"));
        assert!(!body.contains("\"u\":"));
    }

    #[test]
    fn counts_empty_bindings_and_rejects_overflow_without_partial_json() {
        let query = "SELECT * { <urn:s> <urn:p> <urn:o> }";
        let (status, count, body) = sample(query, 1, 4096);
        assert_eq!((status.as_str(), count), ("ok", 1));
        assert!(body.contains("\"bindings\":[{}]"));
        assert_eq!(sample(query, 1, body.len()).2, body);
        assert_eq!(
            sample(query, 0, 4096),
            ("oversized_rows".into(), 1, String::new())
        );
        assert_eq!(
            sample(query, 1, body.len() - 1),
            ("oversized_bytes".into(), 1, String::new())
        );
        assert_eq!(sample("SELECT * { <urn:s> <urn:p> <urn:s> }", 1, 4096).1, 0);
    }

    #[test]
    fn errors_never_echo_request_text() {
        assert_eq!(sample("SELECT ?private WHERE {", 1, 1024).0, "syntax");
        assert_eq!(sample("ASK {}", 1, 1024).0, "unexpected_result");
    }
}
