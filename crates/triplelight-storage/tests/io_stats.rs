//! #262: the always-on `/io-stats` totals (`disk_index::io_totals`) move on a cold block read and on an eviction, and
//! stay flat on a cached reread, with tracing off. Its own test binary with ONE test function, so no other test's
//! reads land in the process-wide counters between two snapshots and the flat check can be exact. It also pins the
//! `/io-stats` wire body (`io_totals_json`, which the server returns as is).
#![cfg(unix)]

use triplelight_core::model::TermId;
use triplelight_storage::disk_index::{io_totals, io_totals_json, write_index, DiskIndex};

// `io_totals()` order, as `/io-stats` prints it: pread_calls, pread_bytes, evicted_blocks.
const IO_PREADS: usize = 0;
const IO_PREAD_BYTES: usize = 1;
const IO_EVICTIONS: usize = 2;

const ROWS_PER_BLOCK: u64 = 256;

fn index(dir: &std::path::Path, name: &str, blocks: u64) -> std::path::PathBuf {
    let rows: Vec<[TermId; 3]> = (1..=blocks * ROWS_PER_BLOCK).map(|i| [TermId(i), TermId(1), TermId(2)]).collect();
    let mut bytes = Vec::new();
    write_index(&mut bytes, rows.into_iter()).unwrap();
    let path = dir.join(name);
    std::fs::write(&path, &bytes).unwrap();
    path
}

#[test]
fn io_totals_move_on_cold_reads_and_evictions_and_stay_flat_on_cached_rereads() {
    assert!(std::env::var_os("TRIPLELIGHT_TRACE_BLOCK_CACHE").is_none(), "the point is the untraced path");
    let dir = std::env::temp_dir().join(format!("rdf-io-stats-262-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();

    // 1. Cold read, then cached rereads.
    let warm = DiskIndex::<3>::open(index(&dir, "warm", 8)).unwrap();
    let t0 = io_totals();
    assert_eq!(warm.block_slice(0, ROWS_PER_BLOCK).unwrap().len(), ROWS_PER_BLOCK as usize);
    let t1 = io_totals();
    assert!(t1[IO_PREADS] > t0[IO_PREADS], "a cold block read is a pread: {t0:?} -> {t1:?}");
    assert!(t1[IO_PREAD_BYTES] > t0[IO_PREAD_BYTES], "and reads bytes: {t0:?} -> {t1:?}");
    for _ in 0..10 { warm.block_slice(0, ROWS_PER_BLOCK).unwrap(); warm.get(17).unwrap(); }
    let t2 = io_totals();
    assert_eq!(t2, t1, "cached rereads add no pread, no byte and no eviction");

    // 2. Evictions: 2^30 shares leave one block per shard (the floor), then every block of a 64-block file read once.
    let tiny = DiskIndex::<3>::open_with_share(index(&dir, "tiny", 64), 1 << 30).unwrap();
    let t3 = io_totals();
    for b in 0..64 { tiny.block_slice(b * ROWS_PER_BLOCK, (b + 1) * ROWS_PER_BLOCK).unwrap(); }
    let t4 = io_totals();
    assert!(t4[IO_PREADS] - t3[IO_PREADS] >= 64, "64 distinct cold blocks: {t3:?} -> {t4:?}");
    assert!(t4[IO_EVICTIONS] > t3[IO_EVICTIONS], "64 blocks through 16 one-block shards evict: {t3:?} -> {t4:?}");

    // 3. The `/io-stats` body a gate reducer parses: these three keys, in this order, plain decimal integers.
    assert_eq!(io_totals_json([3, 12_288, 0]), r#"{"pread_calls":3,"pread_bytes":12288,"evicted_blocks":0}"#);
    assert_eq!(io_totals_json([u64::MAX, 1, 2]), format!(r#"{{"pread_calls":{},"pread_bytes":1,"evicted_blocks":2}}"#, u64::MAX));

    drop((warm, tiny));
    std::fs::remove_dir_all(&dir).unwrap();
}
