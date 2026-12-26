//! The memo is per-thread and the physical counters are per-process. Use
//! fresh processes to keep both mechanisms observable without timing.
use super::*;
use crate::disk_index::{
    cache_trace_snapshot,
    reader::{TailFrame, TailRange},
    transpose_pos,
};
use std::{cell::Cell, process::Command};

const CHILD: &str = "TL_PACKED_BOUNDARY_TEST";

#[test]
fn clipped_references_use_no_extra_io_on_a_memo_hit() {
    if std::env::var_os(CHILD).is_some() {
        exercise(
            std::env::var("TL_PACKED_BOUNDARY").as_deref() != Ok("off"),
            std::env::var("TL_PACKED_DONOR").as_deref() == Ok("run"),
        );
        return;
    }
    let qualified = concat!(
        module_path!(),
        "::clipped_references_use_no_extra_io_on_a_memo_hit"
    );
    let (_, test) = qualified.split_once("::").unwrap();
    for boundary in ["off", "partial", "edges"] {
        for donor in ["off", "run"] {
            let output = Command::new(std::env::current_exe().unwrap())
                .args(["--exact", test, "--nocapture"])
                .env(CHILD, "1")
                .env("TL_PACKED_BOUNDARY", boundary)
                .env("TL_PACKED_DONOR", donor)
                .env("TL_PACKED_SOURCE", "all")
                .env("TL_PACKED_TRACE", "1")
                .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
                .output()
                .unwrap();
            let log = String::from_utf8(output.stderr).unwrap();
            eprintln!("{log}");
            assert!(output.status.success());
            // Cold, warm and invalidated boundary probes per format.
            let rows = if boundary == "off" {
                0
            } else {
                3 * VERSIONS.len()
            };
            assert_eq!(log.matches("packed_boundary ").count(), rows);
        }
    }
}

fn exercise(partial: bool, run: bool) {
    let dir = std::env::temp_dir().join(format!("tl-boundary-{}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend((1..=7 * ROWS).map(|i| [KEY[1], TermId(3 * i as u64), KEY[0]]));
    let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
    pso.sort_unstable();
    for (i, version) in VERSIONS.into_iter().enumerate() {
        let dir = dir.join(i.to_string());
        fs::create_dir(&dir).unwrap();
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
        let idx = DiskIndex::<3>::open(dir.join("pos")).unwrap();
        let source = DiskIndex::<3>::open(dir.join("osp")).unwrap();
        let length = |id: usize| u64::from(source.blocks[id].length);
        let pair = |id: usize| length(id) + length(id + 1);
        let span = BLOCK_ROWS + 3..5 * BLOCK_ROWS + 5;
        for (warm, clear) in [(false, false), (true, false), (true, true)] {
            idx.clear_cache().unwrap();
            if warm {
                idx.block(1).unwrap();
                idx.block(5).unwrap();
            }
            let mut ids = Vec::new();
            let before = cache_trace_snapshot()[4];
            idx.fold_tail(KEY, span.clone(), true, &|| {}, |frame| {
                if ids.is_empty() && warm {
                    // Reentrant memo use must be safe in an arbitrary sink.
                    assert_eq!(idx.get(span.start)?[2], TermId(3 * (span.start + 1)));
                }
                if clear && ids.len() == ROWS - 3 {
                    // Between planning the trailing hit and actually
                    // consuming it, force the epoch to change.
                    idx.clear_cache()?;
                }
                match frame {
                    TailFrame::Column(data) => ids.extend_from_slice(data),
                    TailFrame::Rows(rows) => ids.extend(rows.iter().map(|r| r[2])),
                    _ => panic!("unexpected mask"),
                }
                Ok(())
            })
            .unwrap();
            let after = cache_trace_snapshot()[4];
            assert!(
                ids.into_iter()
                    .eq(span.clone().map(|i| TermId(3 * (i + 1))))
            );
            let first = !warm || !partial;
            let last = first || clear;
            let interior = if run {
                (2..=5).map(length).sum::<u64>()
            } else {
                (2..=4).map(pair).sum()
            };
            let bytes = interior + pair(1) * u64::from(first) + pair(5) * u64::from(last);
            let calls = (if run { 1 } else { 3 }) + u64::from(first) + u64::from(last);
            assert_eq!((after[2] - before[2], after[3] - before[3]), (calls, bytes));
        }
        let single = 3 * BLOCK_ROWS + 5..3 * BLOCK_ROWS + 127;
        idx.block(3).unwrap();
        let begin = cache_trace_snapshot()[4];
        let seen = Cell::new(0);
        let selected = 3..4;
        let window = TailRange::Filtered(single.clone(), std::slice::from_ref(&selected));
        idx.fold_tail(KEY, window, true, &|| {}, |frame| {
            seen.set(seen.get() + 1);
            frame.words(|_, _| Ok(()))
        })
        .unwrap();
        let end = cache_trace_snapshot()[4];
        assert_eq!(seen.get(), 1);
        assert_eq!(end[2] - begin[2], u64::from(!partial));
        assert!(
            idx.fold_tail([KEY[0]; 2], single.clone(), true, &|| {}, |_| panic!())
                .is_err()
        );

        // A cleared memo cannot mask a subsequent disk error.
        idx.clear_cache().unwrap();
        let pos = File::options().write(true).open(dir.join("pos")).unwrap();
        let at = idx.blocks[3].offset;
        let mut b = [0];
        idx.file.read_exact_at(&mut b, at).unwrap();
        pos.write_all_at(&[b[0] ^ 1], at).unwrap();
        assert!(
            idx.fold_tail(KEY, single, true, &|| {}, |_| panic!())
                .is_err()
        );
    }
    fs::remove_dir_all(dir).unwrap();
}
