//! Validate the complete cache lifecycle in a new process per policy.
use super::*;
use crate::{
    block_codec::{Packing, Policy},
    disk_index::{
        BLOCK_ROWS, IndexVersion, cache_trace_snapshot,
        packed::{Mode, Shape},
        transpose_pos, write_index_format,
    },
    model::TermId,
};
use std::{
    fs::{self, File},
    ops::Range,
    os::unix::fs::FileExt,
    process::Command,
    sync::atomic::Ordering,
};

const CHILD: &str = "TL_PACKED_CERTIFICATE_TEST";
const KEY: Key = [TermId(1), TermId(2)];
const FULL: Range<u64> = BLOCK_ROWS..9 * BLOCK_ROWS;

#[test]
fn checked_ranks_are_ordered_epoch_scoped_and_bounded() {
    if let Ok(mode) = std::env::var(CHILD) {
        for version in [
            IndexVersion::V5(Packing::Standard),
            IndexVersion::V6(Policy::All),
        ] {
            exercise(version, mode == "patches");
        }
        return;
    }
    let name = concat!(
        module_path!(),
        "::checked_ranks_are_ordered_epoch_scoped_and_bounded"
    );
    for mode in ["ends", "patches"] {
        let output = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", name.split_once("::").unwrap().1, "--nocapture"])
            .env(CHILD, mode)
            .env("TL_PACKED_CERTIFICATE", mode)
            .env("TL_PACKED_DONOR", "run")
            .env("TL_PACKED_BOUNDARY", "partial")
            .env("TL_PACKED_SOURCE", "all")
            .env("TL_PACKED_TRACE", "1")
            .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
            .output()
            .unwrap();
        let log = String::from_utf8(output.stderr).unwrap();
        eprintln!("{log}");
        assert!(output.status.success());
        assert!(log.contains("packed_certificate published=7 reused=0"));
        assert!(log.contains("packed_certificate published=0 reused=7"));
        assert_eq!(
            log.contains("packed_patches published=1 reused=0"),
            mode == "patches"
        );
        assert_eq!(
            log.contains("packed_patches published=0 reused=1"),
            mode == "patches"
        );
    }
}

fn subject(i: u64) -> u64 {
    // Exactly one interior block has a hole. Only the patch table can skip it.
    7 + i + 9 * u64::from(i >= 5 * BLOCK_ROWS + 23)
}

fn scan<'a>(
    index: &DiskIndex<3>,
    span: impl Into<TailRange<'a>>,
    expected: impl Iterator<Item = u64>,
) -> usize {
    let mut actual = Vec::new();
    let mut hits = 0;
    index
        .fold_tail(KEY, span, true, &|| {}, |frame| {
            hits += usize::from(matches!(frame, TailFrame::Replayed(_)));
            frame.words(|word, mut bits| {
                while bits != 0 {
                    actual.push((word << 6) + u64::from(bits.trailing_zeros()));
                    bits &= bits - 1;
                }
                Ok(())
            })
        })
        .unwrap();
    assert!(actual.into_iter().eq(expected.map(subject)));
    hits
}

fn exercise(version: IndexVersion, patches: bool) {
    let dir = std::env::temp_dir().join(format!("tl-certified-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend((0..10 * BLOCK_ROWS).map(|i| [KEY[1], TermId(subject(i)), KEY[0]]));
    let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
    pso.sort_unstable();
    for (name, rows) in [("osp", &osp), ("pso", &pso)] {
        write_index_format(
            File::create(dir.join(name)).unwrap(),
            rows.len() as u64,
            rows.iter().copied().map(Ok),
            version,
        )
        .unwrap();
    }
    transpose_pos(&dir, true, 1 << 20).unwrap().unwrap();
    let open = |limit| {
        let mut idx = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        idx.packed = Some(Box::new(Pool::new(Mode::Stream, Shape::Adaptive, limit)));
        idx
    };
    let index = open(4 << 20);
    let pool = index.packed.as_ref().unwrap();
    let available = || pool.available.load(Ordering::Relaxed);
    assert_eq!(available(), pool.limit);

    // Failing the first callback cannot mark its rank.
    let first = BLOCK_ROWS..2 * BLOCK_ROWS;
    assert!(
        index
            .fold_tail(KEY, first.clone(), true, &|| {}, |_| Err(io::Error::other(
                "sink"
            )))
            .is_err()
    );
    assert_eq!(scan(&index, FULL, FULL), 0);
    let (bitmap, table, _) =
        Marks::plan(index.instance, index.block_count(), patches, pool.limit).unwrap();
    assert_eq!(bitmap, 8);
    assert_eq!(table > 0, patches);
    let charge = size_of::<Checked>() + 64 + bitmap + table;
    let extra = usize::from(patches);
    assert_eq!(available() + charge, pool.limit);
    let before = cache_trace_snapshot();
    assert_eq!(scan(&index, FULL, FULL), 7 + extra);
    let after = cache_trace_snapshot();
    assert_eq!(after[3][2] - before[3][2], u64::from(!patches));
    assert_eq!(after[4][2] - before[4][2], u64::from(!patches));

    let windows = [1..3, 5..7, 8..9];
    let selected = windows
        .iter()
        .cloned()
        .flatten()
        .flat_map(|rank| (rank as u64 * BLOCK_ROWS)..((rank + 1) as u64 * BLOCK_ROWS));
    assert_eq!(
        scan(&index, TailRange::Filtered(FULL, &windows), selected),
        4 + extra
    );
    let partial = BLOCK_ROWS + 121..2 * BLOCK_ROWS - 1;
    assert_eq!(scan(&index, partial.clone(), partial), 0);
    assert!(
        index
            .fold_tail([KEY[0]; 2], first.clone(), true, &|| {}, |_| panic!())
            .is_err()
    );

    // A pinned reader can outlive a clear. The allocation remains
    // charged until the last user drops it. New readers see no old bits.
    let pin = pool
        .certificates(index.instance, index.block_count(), patches)
        .unwrap()
        .unwrap();
    index.clear_cache().unwrap();
    assert_eq!(available() + charge, pool.limit);
    drop(pin);
    assert_eq!(available(), pool.limit);
    let bits_only = open(4096);
    assert_eq!(scan(&bits_only, FULL, FULL), 0);
    assert_eq!(scan(&bits_only, FULL, FULL), 7);
    let tiny = open(512);
    assert_eq!(scan(&tiny, FULL, FULL), 0);
    assert_eq!(scan(&tiny, FULL, FULL), 0);
    assert_eq!(
        tiny.packed
            .as_ref()
            .unwrap()
            .available
            .load(Ordering::Relaxed),
        512
    );

    std::thread::scope(|scope| {
        for _ in 0..6 {
            scope.spawn(|| {
                scan(&index, FULL, FULL);
            });
        }
    });
    assert_eq!(scan(&index, FULL, FULL), 7 + extra);
    assert_eq!(available() + charge, pool.limit);

    // No cross-index proof, and clearing makes a previously checked
    // corrupted descriptor visible as an error on its next read.
    let other = open(4 << 20);
    let pos = File::options()
        .read(true)
        .write(true)
        .open(dir.join("pos"))
        .unwrap();
    let mut saved = [0u8];
    let at = index.blocks[1].offset;
    pos.read_exact_at(&mut saved, at).unwrap();
    pos.write_all_at(&[saved[0] ^ 1], at).unwrap();
    assert!(
        other
            .fold_tail(KEY, first.clone(), true, &|| {}, |_| panic!())
            .is_err()
    );
    index.clear_cache().unwrap();
    assert!(
        index
            .fold_tail(KEY, first.clone(), true, &|| {}, |_| panic!())
            .is_err()
    );
    pos.write_all_at(&saved, at).unwrap();
    assert_eq!(scan(&index, first.clone(), first), 0);
    fs::remove_dir_all(dir).unwrap();
}
