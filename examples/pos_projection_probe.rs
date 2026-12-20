//! Measure payload read amplification when scanning the POS index directly.
//! This controls only the decoded-block cache. The OS page cache is untouched.
#[cfg(not(unix))]
fn main() {
    panic!("on-disk indexes require Unix");
}

#[cfg(unix)]
fn main() -> Result<(), Box<dyn std::error::Error>> {
    use sha2::{Digest, Sha256};
    use std::{env, fmt::Write, path::PathBuf, time::Instant};
    use triplelight::storage::disk_index::{
        DiskIndex, cache_trace_enabled, cache_trace_snapshot, set_cache_budget_mb,
    };

    let args: Vec<_> = env::args_os().skip(1).map(PathBuf::from).collect();
    if args.is_empty() || !cache_trace_enabled() {
        return Err("usage: TRIPLELIGHT_TRACE_BLOCK_CACHE=1 pos_projection_probe STORE...".into());
    }
    set_cache_budget_mb(64)?;
    let mut expected = None;
    println!("store,pass,rows,scan_ns,pos_reads,pos_bytes,osp_reads,osp_bytes,sha256");
    for (arm, path) in args.iter().enumerate() {
        let index = DiskIndex::<3>::open(path.join("pos"))?;
        let mut columns = std::array::from_fn(|_| Vec::with_capacity(4096));
        for pass in 0..2 {
            let before = cache_trace_snapshot();
            let mut elapsed = 0;
            let mut digest = Sha256::new();
            for start in (0..index.len()).step_by(4096) {
                let end = (start + 4096).min(index.len());
                columns.iter_mut().for_each(Vec::clear);
                let time = Instant::now();
                index.scan_range_into(start, end, &mut columns)?;
                elapsed += time.elapsed().as_nanos();
                for row in 0..(end - start) as usize {
                    for column in &columns {
                        digest.update(column[row].0.to_le_bytes());
                    }
                }
            }
            let after = cache_trace_snapshot();
            let count = |slot: usize, metric: usize| after[slot][metric] - before[slot][metric];
            let hash = digest.finalize();
            let mut hex = String::with_capacity(64);
            for byte in hash {
                write!(hex, "{byte:02x}")?;
            }
            println!(
                "{arm},{pass},{},{elapsed},{},{},{},{},{hex}",
                index.len(),
                count(3, 2),
                count(3, 3),
                count(4, 2),
                count(4, 3)
            );
            if expected.get_or_insert(hash) != &hash {
                return Err("ordered POS row digest mismatch".into());
            }
        }
    }
    Ok(())
}
