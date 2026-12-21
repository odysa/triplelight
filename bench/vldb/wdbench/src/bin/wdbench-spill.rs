//! Diagnostic SELECT driver. Its clocks and private typed answer frames
//! must remain separate from the ordinary warm and cold trial workers.
#[path = "spill/shape.rs"]
mod shape;
#[cfg(test)]
#[path = "spill/tests.rs"]
mod tests;
#[path = "spill/wire.rs"]
mod wire;

use std::error::Error;
use std::io::{self, BufRead, Write};
use std::path::Path;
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
    rows: usize,
    bytes: usize,
}

fn budget(dir: &Path, cap: u64, policy: &str, force: &str) -> Result<MemoryBudget, &'static str> {
    let mut runtime = MemoryBudget::new(cap)
        .with_scratch_dir(dir)
        .with_accounting();
    runtime = match force {
        "auto" => runtime,
        "force" => runtime.with_spill_rows(0),
        _ => return Err("unknown spill condition"),
    };
    if policy == "legacy" {
        return Ok(runtime);
    }
    let stream = runtime.with_streaming_join_scratch(true, true);
    if policy == "stream" {
        return Ok(stream);
    }
    let packed = stream.with_inline_packed_spills().with_packed_join_index();
    match policy {
        "packed" => Ok(packed.with_staged_spill_growth()),
        "observed" => Ok(packed.with_observed_checkpoint_spill_growth(0, u16::MAX, 1)),
        _ => Err("unknown spill policy"),
    }
}

fn classify(kind: QueryErrorKind) -> &'static str {
    match kind {
        QueryErrorKind::Timeout => "timeout",
        QueryErrorKind::ResourceLimit => "memory_limit",
        QueryErrorKind::Unsupported => "unsupported",
        QueryErrorKind::Syntax => "syntax",
        QueryErrorKind::Storage => "storage_error",
        QueryErrorKind::Cancelled => "cancelled",
        QueryErrorKind::GraphState => "graph_error",
    }
}

struct Sample {
    status: &'static str,
    count: usize,
    query_ns: u128,
    encoded_ns: u128,
    binding_ns: Option<u128>,
    body: Vec<u8>,
}

impl Limits {
    fn run(&self, db: &impl Snapshot, budget: &MemoryBudget, raw_ids: bool, text: &str) -> Sample {
        let interrupt = Interrupt::with_timeout(self.timeout);
        let options = Options {
            raw_ids,
            interrupt: Some(&interrupt),
            memory_budget: Some(budget),
            ..Default::default()
        };
        let start = Instant::now();
        let answer = query_with(db, text, &options);
        // The materializing API returns every row together. There
        // is no earlier user-visible binding in this interface.
        let query_ns = start.elapsed().as_nanos();
        let failed = |status, count| Sample {
            status,
            count,
            query_ns,
            encoded_ns: start.elapsed().as_nanos(),
            binding_ns: None,
            body: Vec::new(),
        };
        let answer = match answer {
            Ok(result) => result,
            Err(e) => return failed(classify(e.kind), 0),
        };
        let count = match &answer {
            QueryResult::Ids(ids) if raw_ids => ids.len(),
            QueryResult::Solutions { rows, .. } if !raw_ids => rows.len(),
            _ => return failed("unexpected_result", 0),
        };
        if count > self.rows {
            return failed("oversized_rows", count);
        }
        let mut writer = wire::Body::new(start, self.bytes);
        let written = match &answer {
            QueryResult::Ids(ids) => {
                results::serialize_ids_to(ids, db, db.has_rdf12_terms(), &mut writer)
            }
            _ => writer
                .write_all(results::serialize(&answer).1.as_bytes())
                .map_err(results::WriteIdsError::Io),
        };
        let encoded_ns = start.elapsed().as_nanos();
        match written {
            Ok(()) => {}
            Err(results::WriteIdsError::Io(_)) => return failed("oversized_bytes", count),
            Err(results::WriteIdsError::Storage(_)) => return failed("storage_error", count),
        }
        let (binding_ns, body) = writer.finish();
        if binding_ns.is_some() != (count != 0) {
            return failed("binding_marker", count);
        }
        Sample {
            status: "ok",
            count,
            query_ns,
            encoded_ns,
            binding_ns,
            body,
        }
    }
}

fn reply(out: &mut impl Write, sample: &Sample, budget: &MemoryBudget) -> io::Result<()> {
    let first = sample
        .binding_ns
        .map_or_else(|| "-".to_owned(), |ns| ns.to_string());
    let report = budget.report().expect("accounting always active");
    write!(
        out,
        "{} {} {} {} {} {}",
        sample.status,
        sample.count,
        sample.body.len(),
        sample.query_ns,
        first,
        sample.encoded_ns
    )?;
    for value in [
        report.peak_reserved_bytes,
        report.admitted_bytes,
        report.reserved_bytes,
        report.refusals,
        report.refused_bytes,
        report.unwound_bytes,
        report.materialized_rows,
        report.materialized_bytes,
        report.flat_rows,
        report.flat_bytes,
        report.spill_bytes,
        report.peak_spill_bytes,
        report.live_spill_bytes,
        report.aborted_spill_bytes,
        report.cleanup_failures,
        report.packed_index_selections,
        report.packed_index_fallbacks,
        report.packed_index_bytes,
        report.spill_replacement_requested_bytes,
        report.spill_replacement_committed_bytes,
        report.spill_replacement_denied_bytes,
        report.spill_replacement_failed_bytes,
        report.spill_trials,
        report.spill_rewinds,
        report.spill_discarded_rows,
        report.spill_trial_records,
        report.spill_trial_consumed_bytes,
        report.spill_trial_fetched_bytes,
        report.spill_replay_records,
        report.spill_replay_consumed_bytes,
        report.spill_replay_fetched_bytes,
        report.spill_checkpoint_rows,
        report.spill_skipped_probe_records,
        report.spill_skipped_probe_bytes,
        report.spill_checkpoint_matches,
        report.spill_checkpoint_invalidations,
        report.spill_price_positions,
        report.spill_price_evaluations,
        report.spill_price_selections,
        report.spill_price_certificates,
        u64::from(report.saturated),
    ] {
        write!(out, " {value}")?;
    }
    writeln!(out)?;
    out.write_all(&sample.body)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let mut out = io::stdout().lock();
    if args == ["--shape"] {
        for line in io::stdin().lock().lines() {
            writeln!(out, "{}", shape::classify(&line?))?;
        }
        return Ok(());
    }
    if let [postings, base, cache] = args.as_slice()
        && postings == "--counts"
    {
        disk_index::set_cache_budget_mb(cache.parse()?)?;
        let db = DiskSnapshot::open(base)?;
        writeln!(out, "ready {}", db.count(Perm::Spo, &[])?)?;
        for line in io::stdin().lock().lines() {
            let [a, b] = shape::counts(&db, &line?)?;
            writeln!(out, "{a} {b}")?;
        }
        return Ok(());
    }
    let [command, base, scratch, cache, timeout, rows, bytes] = args.as_slice() else {
        return Err("expected --shape, --counts BASE CACHE_MIB or --execute BASE SCRATCH CACHE_MIB TIMEOUT_S MAX_ROWS MAX_BYTES".into());
    };
    if command != "--execute" {
        return Err("unknown operation".into());
    }
    let scratch = Path::new(scratch);
    if !scratch.is_dir() || scratch.read_dir()?.next().is_some() {
        return Err("dedicated empty scratch directory required".into());
    }
    let limits = Limits {
        timeout: Duration::from_secs(timeout.parse()?),
        rows: rows.parse()?,
        bytes: bytes.parse()?,
    };
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let db = DiskSnapshot::open(base)?;
    writeln!(out, "ready {}", db.count(Perm::Spo, &[])?)?;
    out.flush()?;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let columns: Vec<_> = line.splitn(5, '\t').collect();
        let [mode, cap, policy, force, query] = columns.as_slice() else {
            return Err("malformed request".into());
        };
        let raw_ids = match *mode {
            "ids" => true,
            "owned" => false,
            _ => return Err("unknown interface".into()),
        };
        let runtime = budget(scratch, cap.parse()?, policy, force)?;
        let sample = limits.run(&db, &runtime, raw_ids, query);
        reply(&mut out, &sample, &runtime)?;
        out.flush()?;
    }
    Ok(())
}
