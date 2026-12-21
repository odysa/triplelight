//! Isolate process-wide read counters and the per-thread memo.
use super::*;
use crate::disk_index::{IndexVersion, MEMO_SLOTS, cache_trace_snapshot, write_index_format};
use std::{
    fs::{self, File},
    os::unix::fs::FileExt,
    panic::{AssertUnwindSafe, catch_unwind},
    process::Command,
};

const CHILD: &str = "TL_TEST_EDGE_WORKSPACE";
const KEY: [TermId; 2] = [TermId(1), TermId(2)];
const FIRST: u64 = 2;
const LAST: u64 = 6;

#[test]
fn verified_edges_survive_memo_eviction_and_disappear_after_clear() {
    if let Ok(mode) = std::env::var(CHILD) {
        for version in [
            IndexVersion::V5(block_codec::Packing::Standard),
            IndexVersion::V6(block_codec::Policy::All),
        ] {
            run(&mode, version);
        }
        return;
    }
    let name = concat!(
        module_path!(),
        "::verified_edges_survive_memo_eviction_and_disappear_after_clear"
    );
    for mode in ["off", "partial", "edges"] {
        let output = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode)
            .env("TL_PACKED_BOUNDARY", mode)
            .env("TL_PACKED_TARGET_LIMIT", "span")
            .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
            .env_remove("TL_PACKED_FETCH")
            .env_remove("TL_PACKED_SOURCE")
            .output()
            .unwrap();
        assert!(
            output.status.success(),
            "{mode} {}",
            String::from_utf8_lossy(&output.stderr)
        );
        assert!(String::from_utf8_lossy(&output.stdout).contains("1 passed"));
    }
}

fn run(mode: &str, version: IndexVersion) {
    let dir = std::env::temp_dir().join(format!("tl-edges-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let pos = dir.join("pos");
    let count = (LAST + 1 + MEMO_SLOTS as u64) * BLOCK_ROWS;
    let data = (1..=count).map(|id| Ok([KEY[0], KEY[1], TermId(id)]));
    write_index_format(File::create(&pos).unwrap(), count, data, version).unwrap();
    // Recover offsets directly from the serialized V5/V6 directory.
    let bytes = fs::read(&pos).unwrap();
    let end = bytes.len() - 32;
    let start = end - 36 * (count / BLOCK_ROWS) as usize;
    let lengths: Vec<u64> = bytes[start..end]
        .as_chunks::<36>()
        .0
        .iter()
        .map(|m| u64::from_le_bytes(m[28..].try_into().unwrap()))
        .collect();
    assert_eq!(lengths.iter().sum::<u64>(), (start - 24) as u64);
    let idx = DiskIndex::<3>::open(&pos).unwrap();
    for clipped in [false, true] {
        for evict in [false, true] {
            for clear in [false, true] {
                idx.clear_cache().unwrap();
                idx.block(FIRST).unwrap();
                idx.block(LAST).unwrap();
                if evict {
                    for rank in LAST + 1..=LAST + MEMO_SLOTS as u64 {
                        idx.block(rank).unwrap();
                    }
                }
                let cut = u64::from(clipped) * 17;
                let interval = FIRST * BLOCK_ROWS + cut..(LAST + 1) * BLOCK_ROWS - cut;
                let saved = mode == "edges" || (mode == "partial" && clipped && !evict);
                verify(&idx, &lengths, interval, saved, clear);
            }
        }
    }
    let span = FIRST * BLOCK_ROWS..(LAST + 1) * BLOCK_ROWS;
    idx.block(FIRST).unwrap();
    idx.block(LAST).unwrap();
    let cancelled = catch_unwind(AssertUnwindSafe(|| {
        let _ = idx.fold_frames(KEY, span.clone(), true, None, &|| {}, |_| {
            panic!("interrupted callback")
        });
    }));
    assert!(cancelled.is_err());
    // The cache must be reusable after unwinding. A cached full
    // frame still checks the actual prefix before the consumer.
    assert!(
        idx.fold_frames([KEY[0]; 2], span.clone(), true, None, &|| {}, |_| panic!())
            .is_err()
    );
    verify(&idx, &lengths, span.clone(), mode == "edges", false);
    idx.clear_cache().unwrap();
    let file = File::options().read(true).write(true).open(&pos).unwrap();
    let at = 24 + lengths[..LAST as usize].iter().sum::<u64>();
    let mut first = [0];
    file.read_exact_at(&mut first, at).unwrap();
    file.write_all_at(&[first[0] ^ 1], at).unwrap();
    let mut frames = 0;
    let broken = idx.fold_frames(KEY, span, true, None, &|| {}, |_| {
        frames += 1;
        Ok(())
    });
    assert!(broken.is_err());
    assert_eq!(frames, LAST - FIRST);
    fs::remove_dir_all(dir).unwrap();
}

fn verify(idx: &DiskIndex<3>, lengths: &[u64], interval: Range<u64>, saved: bool, clear: bool) {
    let before = cache_trace_snapshot()[3];
    let mut seen = Vec::new();
    let mut frames = 0;
    let window = FIRST as usize..LAST as usize + 1;
    let span = TailRange::Filtered(interval.clone(), std::slice::from_ref(&window));
    idx.fold_frames(KEY, span, true, None, &|| {}, |frame| {
        if clear && frames == 1 {
            // The trailer was selected. Invalidate both caches while
            // middle frames are in flight, then require a verified read.
            idx.clear_cache()?;
        }
        frames += 1;
        frame.words(|word, mut mask| {
            while mask != 0 {
                seen.push(word * 64 + u64::from(mask.trailing_zeros()));
                mask &= mask - 1;
            }
            Ok(())
        })
    })
    .unwrap();
    let after = cache_trace_snapshot()[3];
    assert_eq!(frames, LAST - FIRST + 1);
    assert!(seen.into_iter().eq(interval.map(|i| i + 1)));
    let bytes: u64 = (FIRST..=LAST)
        .filter(|&i| !(saved && (i == FIRST || i == LAST && !clear)))
        .map(|i| lengths[i as usize])
        .sum();
    assert_eq!(after[3] - before[3], bytes);
    assert_eq!(after[2] - before[2], 1 + u64::from(saved && clear));
}
