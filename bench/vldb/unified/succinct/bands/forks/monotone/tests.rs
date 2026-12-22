use super::super::super::super::{Orientation, Relation, Shape};
use super::*;

#[test]
fn the_arena_reserves_only_a_whole_pair_of_slices() {
    for n in 1..=193 {
        let floor = n + n / 2;
        for live in (0..=n + 15).step_by(3) {
            for cap in [0, 1, 3, n / 2, n, usize::MAX] {
                let mut plan = Monotone::new(n, 1, n, cap);
                let baseline = live + plan.limit / 4;
                plan.fit(live);
                let allowed = cap.min(n);
                let words = floor.saturating_sub(baseline);
                let feasible = (0..=allowed).rev().find(|k| k + k / 2 <= words).unwrap();
                assert_eq!(plan.dense, feasible + feasible / 2);
                assert!(plan.slots() + live <= baseline.max(floor));
            }
        }
    }
}

#[test]
fn overlapping_siblings_have_disjoint_censuses_even_after_stops() {
    for grid in [false, true] {
        let mut rows = vec![];
        for s in 0..27 {
            for o in 0..128 {
                if grid || s == 0 || (s * 31 + o * 73) % 19 <= s / 4 {
                    rows.push([s, 0, o]);
                }
            }
        }
        let mut oracle = rows
            .iter()
            .map(|&[s, _, o]| (o as u32, s as u32))
            .collect::<Vec<_>>();
        oracle.sort_unstable();
        let n = rows.len();
        for axis in [
            Orientation::Binary,
            Orientation::BranchDepth(5),
            Orientation::Ternary(Some(6)),
        ] {
            let index = Relation::residual::<u32>(
                &rows,
                None,
                vec![],
                None,
                "off",
                None,
                Shape { axis, forest: None },
            );
            assert!(index.bands.branch().is_some());
            let mut nontrivial = false;
            for mode in [Mode::Off, Mode::Bound, Mode::Once] {
                for cap in [0, 1, 16, 27, 61, n / 2 - 1, n / 2, n / 2 + 1, n] {
                    let mut plan = Monotone::new(n, 27, 128, cap);
                    plan.mode = mode;
                    for limit in [1, n / 2, n, n + 1] {
                        let mut i = 0;
                        let mut w = Work::default();
                        let stats = plan.run(&index.bands, 0..27, &mut w, &mut |o, s, _| {
                            assert_eq!((o, s), oracle[i]);
                            i += 1;
                            i < limit
                        });
                        assert_eq!(i, limit.min(n));
                        assert_eq!(stats.finished, limit > n);
                        assert!(stats.queued + stats.dense <= w.buffered);
                        assert!(stats.census_reads <= w.read_bytes);
                        assert!(stats.census_edges <= n as u64);
                        assert!(stats.dense <= n as u64);
                        assert!(stats.heap_bytes <= 4 * plan.slots());
                        if mode != Mode::Once {
                            assert_eq!(stats.probes, 0);
                        }
                        if mode == Mode::Off {
                            assert_eq!(stats.batches, 0);
                        }
                        if cap == n && mode != Mode::Off {
                            assert_eq!((stats.probes, stats.batches, stats.queued), (0, 1, 0));
                        }
                        if stats.probes >= 2 && stats.batches >= 2 {
                            nontrivial = true;
                        }
                    }
                }
            }
            if !grid {
                assert!(nontrivial);
            }
        }
    }
}
