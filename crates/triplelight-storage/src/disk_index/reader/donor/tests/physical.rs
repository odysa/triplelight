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
        check_reads(mode == "carry");
        return;
    }
    let qualified = concat!(module_path!(), "::physical_donor_bytes");
    let (_, test) = qualified.split_once("::").unwrap();
    for mode in ["off", "carry"] {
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
        assert_eq!(log.matches("physical_donor ").count(), 4);
        assert_eq!(
            log.matches("packed_donor ").count(),
            if mode == "carry" { 4 } else { 0 }
        );
    }
}

fn check_reads(carry: bool) {
    let root = std::env::temp_dir().join(format!("tl-physical-donor-{}", std::process::id()));
    fs::create_dir(&root).unwrap();
    let mut osp = vec![[TermId(1), TermId(1), TermId(5)]];
    osp.extend((1..=7 * ROWS).map(|i| [KEY[1], TermId(3 * i as u64), KEY[0]]));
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
        for windows in [vec![1..3, 3..5], vec![1..3, 4..6]] {
            let ranks: Vec<_> = windows.iter().cloned().flatten().collect();
            let donors: Vec<_> = ranks.iter().flat_map(|&r| [r, r + 1]).collect();
            let unique: BTreeSet<_> = donors.iter().copied().collect();
            let len = |&i: &usize| u64::from(source.blocks[i].length);
            let repeated: u64 = donors.iter().map(len).sum();
            let once: u64 = unique.iter().map(len).sum();
            let span = TailRange::Filtered(0..7 * BLOCK_ROWS, &windows);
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
                "physical_donor version={} carry={carry} calls={calls} read={read} once={once} repeated={repeated}",
                i + 5
            );
            assert!(once < repeated);
            assert_eq!(read, if carry { once } else { repeated });
            assert!(calls >= ranks.len() as u64);
        }
    }
    fs::remove_dir_all(root).unwrap();
}
