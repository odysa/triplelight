//! One immutable disk snapshot, one owned COUNT twice, one process.
//! Snapshot construction and open are outside both measurement intervals.
use std::error::Error;
use triplelight::exec::{MemoryBudget, Options, QueryResult, query_with, results};
use triplelight::storage::{DiskSnapshot, disk_index};

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, base, text] = args.as_slice() else {
        return Err("expected snapshot directory and COUNT query".into());
    };
    disk_index::set_cache_budget_mb(32)?;
    if !disk_index::cache_trace_enabled() {
        return Err("missing block cache observation".into());
    }
    let snapshot = DiskSnapshot::open(base)?;
    for pass in 1..=2 {
        let memory = MemoryBudget::new(128 << 20).with_accounting();
        let options = Options {
            raw_ids: false,
            memory_budget: Some(&memory),
            ..Default::default()
        };
        eprintln!("measurement {pass}");
        let before = disk_index::cache_trace_snapshot();
        let result = query_with(&snapshot, text, &options)?;
        if !matches!(&result, QueryResult::Solutions {rows, ..} if rows.len() == 1) {
            return Err("expected a singleton owned result".into());
        }
        let (_, body) = results::serialize(&result);
        drop(result);
        let after = disk_index::cache_trace_snapshot();
        let delta: [[u64; 5]; disk_index::TRACE_SLOTS] =
            std::array::from_fn(|i| std::array::from_fn(|j| after[i][j] - before[i][j]));
        let report = memory.report().ok_or("unmetered query")?;
        if report.saturated || report.live_spill_bytes != 0 || report.cleanup_failures != 0 {
            return Err("invalid or incomplete measurement".into());
        }
        println!(
            concat!(
                "{{\"pass\":{},\"reply\":{},\"cache\":{:?},",
                "\"peak\":{},\"held\":{},\"spill\":{},\"refusals\":{},",
                "\"rows\":{},\"flat\":{},\"admitted\":{}}}"
            ),
            pass,
            body,
            delta,
            report.peak_reserved_bytes,
            report.reserved_bytes,
            report.spill_bytes,
            report.refusals,
            report.materialized_rows,
            report.flat_rows,
            report.admitted_bytes,
        );
    }
    Ok(())
}
