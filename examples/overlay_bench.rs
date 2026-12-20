//! Embedded driver for bench/vldb/admission/updates.py. Copy this file unchanged
//! to each revision and build with identical release flags.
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
    use std::path::Path;
    use std::time::{Duration, Instant};
    use triplelight::embedded::Database;
    use triplelight::exec::{QueryResult, results};
    use triplelight::rdf::NamedNode;
    use triplelight::storage::{self, Dictionary, DiskSnapshot};

    let args: Vec<_> = std::env::args().collect();
    if let [_, mode, input, base, subjects] = args.as_slice()
        && mode == "build"
    {
        let n = subjects.parse::<u64>()?;
        storage::external_build::force_external_build();
        storage::build_disk_snapshot(base, Some(Path::new(input)))?;
        let disk = DiskSnapshot::open(base)?;
        disk.verify()?;
        // In the generated graph the subject IRIs sort together, in numeric order.
        for i in [0, n.checked_sub(1).ok_or("empty subject range")?] {
            let subject = NamedNode::new(format!("urn:s:{i:012}"))?;
            println!(
                "{}",
                disk.lookup(&subject.into())?.ok_or("missing subject")?.0
            );
        }
        return Ok(());
    }

    let [_, store, cache, update, queries] = args.as_slice() else {
        return Err(
            "usage: overlay_bench build INPUT BASE SUBJECTS | STORE CACHE_MIB UPDATE QUERIES"
                .into(),
        );
    };
    if !Path::new(store).join("CURRENT").is_file() {
        return Err("expected a disposable store with CURRENT".into());
    }
    let update = fs::read_to_string(update)?;
    let text = fs::read_to_string(queries)?;
    let mut queries = text.lines();
    let full = queries.next().ok_or("missing snapshot query")?;
    storage::disk_index::set_cache_budget_mb(cache.parse()?)?;
    let db = Database::open(store)?;
    let wait = Instant::now();
    while !db.stats_ready() {
        if wait.elapsed() > Duration::from_secs(300) {
            return Err("optimizer statistics failed to become ready".into());
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let held = db.read();
    let query = |phase: &str, text: &str| -> Result<(), Box<dyn std::error::Error>> {
        let start = Instant::now();
        let result = if phase == "held" {
            held.query(text)?
        } else {
            db.query(text)?
        };
        let QueryResult::Solutions { rows, .. } = &result else {
            return Err("expected owned SELECT bindings".into());
        };
        for row in rows {
            std::hint::black_box(row.as_slice());
        }
        let ns = start.elapsed().as_nanos();
        // Serialize every result for the independent typed oracle outside the timer.
        println!(
            "{phase}\t{ns}\t{}\t{}",
            rows.len(),
            results::serialize(&result).1
        );
        Ok(())
    };
    // First touch, admission and a resident request precede the mutation.
    for _ in 0..3 {
        query("base", full)?;
    }
    let (changed, ns) = if update.is_empty() {
        (0, 0)
    } else {
        let start = Instant::now();
        let changed = db.update(&update)?;
        (changed, start.elapsed().as_nanos())
    };
    println!("update\t{ns}\t{changed}\t{}", db.stats_ready());
    for text in queries {
        query("request", text)?;
    }
    query("held", full)?;
    query("latest", full)
}
