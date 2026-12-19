//! Companion to bench/vldb/modes.py. Each process uses a disposable database
//! containing a byte-for-byte copy of the HTTP server's immutable base.
#[cfg(target_os = "linux")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

#[cfg(not(unix))]
fn main() {
    panic!("the persistent embedded API requires Unix");
}

#[cfg(unix)]
fn main() -> Result<(), Box<dyn std::error::Error>> {
    use std::fs;
    use std::hash::{DefaultHasher, Hash, Hasher};
    use std::hint::black_box;
    use std::path::Path;
    use std::time::{Duration, Instant};
    use triplelight::embedded::Database;
    use triplelight::exec::{QueryResult, results};

    // A cheap guard against changed answers between repetitions in this
    // process. The portable, typed SHA-256 comparison happens in modes.py.
    fn fingerprint(result: &QueryResult) -> u64 {
        let mut hash = DefaultHasher::new();
        match result {
            QueryResult::Ids(ids) => {
                ids.vars.hash(&mut hash);
                ids.rows.hash(&mut hash);
                ids.ids.hash(&mut hash);
                let mut scratch: Vec<_> = ids.scratch.iter().collect();
                scratch.sort_unstable_by_key(|(id, _)| **id);
                scratch.hash(&mut hash);
            }
            QueryResult::Solutions { vars, rows } => {
                vars.hash(&mut hash);
                rows.hash(&mut hash);
            }
            _ => unreachable!(),
        }
        hash.finish()
    }

    let args: Vec<_> = std::env::args().collect();
    let [_, store, mode, runs, output, files @ ..] = args.as_slice() else {
        return Err("usage: embedded_bench STORE owned|ids RUNS OUTPUT QUERY.rq ...".into());
    };
    let runs = runs.parse::<usize>()?;
    if runs == 0 || files.is_empty() || !matches!(mode.as_str(), "owned" | "ids") {
        return Err("need a mode, positive sample count and at least one SELECT".into());
    }
    if !Path::new(store).join("CURRENT").is_file() {
        return Err("expected a prepared store with CURRENT".into());
    }
    fs::create_dir(output)?;
    triplelight::storage::disk_index::set_cache_budget_mb(6144)?;
    let started = Instant::now();
    let db = Database::open(store)?;
    while !db.stats_ready() {
        if started.elapsed() > Duration::from_secs(300) {
            return Err("optimizer statistics failed to become ready".into());
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    eprintln!("open and statistics in {:?}", started.elapsed());

    for (index, file) in files.iter().enumerate() {
        let text = fs::read_to_string(file)?;
        let mut seen = std::collections::HashSet::new();
        for sample in 0..runs.checked_add(2).ok_or("too many samples")? {
            let start = Instant::now();
            let result = if mode == "owned" {
                db.query(&text)?
            } else {
                db.read().query_ids(&text)?
            };
            let count = match &result {
                QueryResult::Solutions { rows, .. } => {
                    for row in rows {
                        black_box(row.as_slice());
                    }
                    rows.len()
                }
                QueryResult::Ids(ids) => {
                    for row in ids.ids.chunks(ids.width().max(1)) {
                        black_box(row);
                    }
                    ids.len()
                }
                _ => return Err("SELECT required".into()),
            };
            let ns = start.elapsed().as_nanos();
            // Stop the clock before hashing, decoding IDs, serializing or doing
            // file I/O. Export each distinct result for independent checking.
            if seen.insert(fingerprint(&result)) {
                let body = match &result {
                    QueryResult::Ids(ids) => db.read().serialize_ids(ids)?,
                    _ => results::serialize(&result).1,
                };
                fs::write(
                    Path::new(output).join(format!("{index}-{sample}.json")),
                    body,
                )?;
            }
            let before_drop = Instant::now();
            drop(result);
            let drop_ns = before_drop.elapsed().as_nanos();
            println!("{index} {sample} {count} {ns} {drop_ns}");
        }
    }
    Ok(())
}
