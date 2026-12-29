//! Controlled, read-only WDBench passes over a prepared V5 or compact base.
//! This benchmark bypasses construction of optimizer statistics on both arms.
#[path = "../bench/vldb/passes.rs"]
mod passes;

#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

use std::fs;
use std::hash::{DefaultHasher, Hash, Hasher};
use std::hint::black_box;
use std::path::Path;
use std::time::Duration;

use triplelight::exec::{Interrupt, MemoryBudget, Options, QueryResult, query_with, results};
use triplelight::model::Perm;
use triplelight::storage::{DiskSnapshot, Snapshot, disk_index};

fn fingerprint(result: &QueryResult) -> u64 {
    let QueryResult::Solutions { vars, rows } = result else {
        unreachable!();
    };
    let mut hash = DefaultHasher::new();
    vars.hash(&mut hash);
    rows.hash(&mut hash);
    hash.finish()
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args().collect();
    let [_, store, mode, runs, output, files @ ..] = args.as_slice() else {
        return Err("usage: embedded_bench STORE owned passes OUTPUT QUERY.rq ...".into());
    };
    if mode != "owned" || runs != "passes" || std::env::var_os("TL_EXPORT_PIPE").is_some() {
        return Err("expected owned passes and file exports".into());
    }
    let schedule = passes::Passes::new(files, runs)?;
    let root = Path::new(store);
    if fs::read(root.join("CURRENT"))? != b"base-0\n" {
        return Err("expected the isolated base-0 snapshot".into());
    }
    fs::create_dir(output)?;
    disk_index::set_cache_budget_mb(std::env::var("BENCH_CACHE_MIB")?.parse()?)?;
    let snapshot = DiskSnapshot::open(root.join("base-0"))?;
    if snapshot.count(Perm::Spo, &[])? != 1_253_567_798 {
        return Err("expected the registered WDBench graph".into());
    }
    eprintln!("disk snapshot ready without optimizer statistics");
    schedule.run(
        Path::new(output),
        |text| {
            let budget = MemoryBudget::spilling(1 << 30);
            let interrupt = Interrupt::with_timeout(Duration::from_secs(60));
            let options = Options {
                raw_ids: false,
                interrupt: Some(&interrupt),
                memory_budget: Some(&budget),
                ..Default::default()
            };
            let result = query_with(&snapshot, text, &options)?;
            let QueryResult::Solutions { rows, .. } = &result else {
                return Err("SELECT required".into());
            };
            for row in rows {
                black_box(row.as_slice());
            }
            let count = rows.len();
            Ok((result, count))
        },
        fingerprint,
        |answer, path| {
            fs::write(path, results::serialize(answer).1)?;
            Ok(())
        },
    )
}
