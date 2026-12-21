//! Boolean-only probe, staged into a separate frozen bench/vldb/wdbench
//! package by compile_ask.py. SELECT protocols remain unchanged.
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

fn ask(
    snapshot: &impl Snapshot,
    query: &str,
    timeout: Duration,
    bytes: u64,
) -> (&'static str, u128, String) {
    let interrupt = Interrupt::with_timeout(timeout);
    let budget = MemoryBudget::spilling(bytes);
    let options = Options {
        interrupt: Some(&interrupt),
        memory_budget: Some(&budget),
        raw_ids: false,
        ..Default::default()
    };
    let start = Instant::now();
    let result = query_with(snapshot, query, &options);
    let status = match &result {
        Ok(QueryResult::Boolean(value)) => {
            black_box(*value);
            "ok"
        }
        Ok(_) => "unexpected_result",
        Err(e) => match e.kind {
            QueryErrorKind::Timeout => "timeout",
            QueryErrorKind::ResourceLimit => "memory_limit",
            QueryErrorKind::Unsupported => "unsupported",
            QueryErrorKind::Syntax => "syntax",
            QueryErrorKind::Storage => "storage_error",
            QueryErrorKind::Cancelled | QueryErrorKind::GraphState => "error",
        },
    };
    let ns = start.elapsed().as_nanos();
    let body = match result {
        Ok(result @ QueryResult::Boolean(_)) => results::serialize(&result).1,
        _ => String::new(),
    };
    (status, ns, body)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args = std::env::args().collect::<Vec<_>>();
    let [_, store, cache, seconds, memory, _rows, max_bytes] = args.as_slice() else {
        return Err("expected store, cache, timeout, memory, rows and bytes".into());
    };
    let timeout = Duration::try_from_secs_f64(seconds.parse()?)?;
    let bytes = memory
        .parse::<u64>()?
        .checked_mul(1 << 20)
        .ok_or("memory overflow")?;
    let cap = max_bytes.parse::<usize>()?;
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let snapshot = DiskSnapshot::open(store)?;
    let mut output = io::stdout().lock();
    writeln!(output, "ready {}", snapshot.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for line in io::stdin().lock().lines() {
        let (status, ns, body) = ask(&snapshot, &line?, timeout, bytes);
        if body.len() <= cap {
            writeln!(output, "{status} {ns} 0 {}", body.len())?;
            output.write_all(body.as_bytes())?;
        } else {
            writeln!(output, "oversized_bytes {ns} 0 0")?;
        }
        output.flush()?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::MemorySnapshot;

    #[test]
    fn validates_boolean_only() {
        let graph = MemorySnapshot::from_ntriples("<urn:s> <urn:p> <urn:o> .".as_bytes()).unwrap();
        let run = |q: &str| ask(&graph, q, Duration::from_secs(1), 1 << 20);
        for (needle, value) in [("urn:o", true), ("urn:absent", false)] {
            let (status, _, body) = run(&format!("ASK {{ <urn:s> <urn:p> <{needle}> }}"));
            assert_eq!(status, "ok");
            assert_eq!(body, format!("{{\"head\":{{}},\"boolean\":{value}}}"));
        }
        let (status, _, body) = run("SELECT * WHERE { ?s ?p ?o }");
        assert_eq!(status, "unexpected_result");
        assert!(body.is_empty());
    }
}
