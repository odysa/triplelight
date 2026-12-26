//! The production read counter is process-wide. Launch each policy in
//! isolation to compare measured OSP bytes with an independent directory sum.
use super::*;
use crate::disk_index::{
    cache_trace_snapshot,
    reader::{TailFrame, TailRange},
    transpose_pos,
};
use std::{collections::BTreeSet, process::Command};

const CHILD: &str = "TL_DONOR_TEST_CHILD";

#[test]
fn physical_donor_bytes() {
    if let Ok(mode) = std::env::var(CHILD) {
        check_reads(&mode);
        return;
    }
    let qualified = concat!(module_path!(), "::physical_donor_bytes");
    let (_, test) = qualified.split_once("::").unwrap();
    for mode in ["off", "carry", "run"] {
        let result = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", test, "--nocapture"])
            .env(CHILD, mode)
            .env("TL_PACKED_DONOR", mode)
            .env("TL_PACKED_SOURCE", "shared")
            .env("TL_PACKED_TRACE", "1")
            .env("TRIPLELIGHT_TRACE_BLOCK_CACHE", "1")
            .output()
            .unwrap();
        let log = String::from_utf8(result.stderr).unwrap();
        eprintln!("{log}");
        assert!(result.status.success());
        // Five window and read-cap combinations per wire format.
        let cases = 5 * VERSIONS.len();
        assert_eq!(log.matches("physical_donor ").count(), cases);
        assert_eq!(
            log.matches("packed_donor ").count(),
            if mode == "off" { 0 } else { cases }
        );
        assert_eq!(
            log.matches("packed_run ").count(),
            if mode == "run" { cases } else { 0 }
        );
    }
}

fn check_reads(mode: &str) {
    let root = std::env::temp_dir().join(format!("tl-physical-donor-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend((1..=22 * ROWS).map(|i| [KEY[1], TermId(3 * i as u64), KEY[0]]));
    let mut pso: Vec<_> = osp.iter().map(|&[o, s, p]| [p, s, o]).collect();
    pso.sort_unstable();
    for (i, version) in VERSIONS.into_iter().enumerate() {
        let dir = root.join(i.to_string());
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
        let contiguous = 1..5;
        let long = 1..21;
        let split = [1..3, 3..5];
        let hole = [1..3, 4..6];
        // Both a selection gap and a new raw span force another call.
        // Adjacent raw spans can still carry a validated lane between calls.
        for (windows, cap, batches) in [
            (std::slice::from_ref(&contiguous), None, 1),
            (std::slice::from_ref(&long), None, 2),
            (std::slice::from_ref(&long), Some(2 * REFERENCE), 10),
            (&split[..], None, 2),
            (&hole[..], None, 2),
        ] {
            let ranks: Vec<_> = windows.iter().cloned().flatten().collect();
            let donors: Vec<_> = ranks.iter().flat_map(|&r| [r, r + 1]).collect();
            let unique: BTreeSet<_> = donors.iter().copied().collect();
            let len = |&i: &usize| u64::from(source.blocks[i].length);
            let repeated: u64 = donors.iter().map(len).sum();
            let once: u64 = unique.iter().map(len).sum();
            let span = match cap {
                Some(limit) => TailRange::All(BLOCK_ROWS..21 * BLOCK_ROWS, limit),
                None => TailRange::Filtered(0..22 * BLOCK_ROWS, windows),
            };
            let mut output = Vec::new();
            let begin = cache_trace_snapshot()[4];
            idx.fold_tail(KEY, span, true, &|| {}, |frame| {
                let TailFrame::Column(ids) = frame else {
                    panic!("expected a complete shared projection")
                };
                output.extend_from_slice(ids);
                Ok(())
            })
            .unwrap();
            let end = cache_trace_snapshot()[4];
            let expected = ranks
                .iter()
                .flat_map(|r| r * ROWS + 1..=r * ROWS + ROWS)
                .map(|i| TermId(3 * i as u64));
            assert!(output.into_iter().eq(expected));
            let read = end[3] - begin[3];
            let calls = end[2] - begin[2];
            eprintln!(
                "physical_donor version={} mode={mode} calls={calls} read={read} once={once} repeated={repeated}",
                std::str::from_utf8(&version.magic::<3>()[6..])
                    .unwrap()
                    .parse::<u8>()
                    .unwrap()
            );
            assert!(once < repeated);
            assert_eq!(read, if mode == "off" { repeated } else { once });
            assert_eq!(
                calls,
                if mode == "run" {
                    batches
                } else {
                    ranks.len() as u64
                }
            );
        }
    }
    fs::remove_dir_all(root).unwrap();
}
