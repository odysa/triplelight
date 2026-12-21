//! Synthetic scalar diagnostics. One supervised process, one graph,
//! an empty transport check and two measured executions of one query.
use std::{
    error::Error,
    io::{self, BufRead, Write},
    time::{Duration, Instant},
};
use triplelight::{
    exec::{Interrupt, MemoryBudget, Options, QueryResult, query_with, results},
    model::Perm,
    storage::{DiskSnapshot, Snapshot, disk_index},
};

type Counts = [[u64; 5]; disk_index::TRACE_SLOTS];

fn delta(before: &Counts, after: &Counts, slots: std::ops::Range<usize>, metric: usize) -> u64 {
    slots.map(|k| after[k][metric] - before[k][metric]).sum()
}

fn request(
    graph: &DiskSnapshot,
    text: &str,
    output: &mut impl Write,
) -> Result<(), Box<dyn Error>> {
    if text.is_empty() {
        writeln!(output, "pong")?;
        return Ok(());
    }
    let interrupt = Interrupt::with_timeout(Duration::from_secs(3));
    let budget = MemoryBudget::new(128 << 20);
    let options = Options {
        raw_ids: true,
        interrupt: Some(&interrupt),
        memory_budget: Some(&budget),
        ..Default::default()
    };
    let before = disk_index::cache_trace_snapshot();
    let started = Instant::now();
    let answer = query_with(graph, text, &options);
    let elapsed = started.elapsed().as_nanos();
    let after = disk_index::cache_trace_snapshot();
    let mut body = Vec::new();
    let status = match answer {
        Ok(QueryResult::Ids(ids)) if ids.len() == 1 => {
            if results::serialize_ids_to(&ids, graph, graph.has_rdf12_terms(), &mut body).is_ok()
                && body.len() <= 4096
            {
                "ok".to_string()
            } else {
                body.clear();
                "invalid".to_string()
            }
        }
        Ok(_) => "unexpected".to_string(),
        Err(e) => format!("{:?}", e.kind),
    };
    write!(output, "{status} {elapsed} {}", body.len())?;
    // First six slots are the triple indexes. Two dictionary slots
    // are separate, and no synthetic query addresses a named graph.
    for slots in [0..6, 6..8] {
        for metric in 0..5 {
            write!(output, " {}", delta(&before, &after, slots.clone(), metric))?;
        }
    }
    writeln!(output)?;
    output.write_all(&body)?;
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, store] = args.as_slice() else {
        return Err("usage: factor_probe STORE".into());
    };
    disk_index::set_cache_budget_mb(64)?;
    let graph = DiskSnapshot::open(store)?;
    let mut output = io::stdout().lock();
    writeln!(output, "ready {}", graph.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for text in io::stdin().lock().lines() {
        request(&graph, &text?, &mut output)?;
        output.flush()?;
    }
    Ok(())
}
