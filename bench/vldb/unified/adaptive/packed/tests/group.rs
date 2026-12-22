//! Check the direct counter path against the untouched run merge.
use super::*;

fn sample(labels: Vec<u64>, ranks: &[u8], linked: bool, private: bool) -> Vec<u8> {
    let owners = (0..ranks.len() as u64).collect();
    let axes = Endpoints::install(
        &[owners, labels],
        Some((1, ranks, Layout::Ascending, linked)),
        [false, private],
    );
    let mut bytes = vec![];
    let mut sink = Sink::new(Some(&mut bytes)).unwrap();
    axes.save(&mut sink).unwrap();
    sink.finish().unwrap();
    bytes
}

fn measure(bytes: &[u8], n: usize, grouping: Grouping) -> (Vec<(u64, u64)>, Work, Natural) {
    let (mut src, _, _) = Input::new(bytes).unwrap();
    let mut w = Work::default();
    let mut t = Natural {
        grouping,
        ..Default::default()
    };
    let mut out = [vec![], vec![]];
    let grid = Endpoints::margins(
        &mut src,
        n,
        [Some(0), Some(1)],
        &mut out,
        &mut w,
        &mut t,
        |_, _, _, _| Ok((0..n).map(|_| true)),
    )
    .unwrap();
    src.finish().unwrap();
    assert!(grid.is_none());
    let [owner, target] = out;
    assert!(owner.into_iter().eq((0..n as u64).map(|x| (x, 1))));
    (target, w, t)
}

#[test]
fn every_policy_preserves_multiplicity_and_each_claimed_bound() {
    let mut counts = [0; 4];
    for n in [
        2usize, 3, 4, 8, 19, 20, 21, 32, 64, 127, 128, 129, 249, 255, 256,
    ] {
        for d in [2usize, 3, 5, 8, 15, 16, 20, 21, 32, 64, 93, 128, 255, 256] {
            if d > n {
                continue;
            }
            for placement in 0..3 {
                let ranks: Vec<_> = (0..n)
                    .map(|i| {
                        (match placement {
                            0 => i * d / n,
                            1 => (n - i - 1) * d / n,
                            _ => i % d,
                        }) as u8
                    })
                    .collect();
                let links = ranks.windows(2).any(|v| v[0] == v[1]);
                for linked in [false, true] {
                    if linked && !links {
                        continue;
                    }
                    for style in 0..4 {
                        let labels: Vec<_> = (0..d as u64)
                            .map(|i| match style {
                                0 => i,
                                1 => 255 * i / (d - 1) as u64,
                                _ => u64::MAX - ((d - 1) as u64 - i) * (1 << 48),
                            })
                            .collect();
                        let bytes = sample(labels.clone(), &ranks, linked, style == 3);
                        let mut expected = vec![0u64; d];
                        for &x in &ranks {
                            expected[usize::from(x)] += 1;
                        }
                        let reference: Vec<_> = labels.into_iter().zip(expected).collect();
                        let (old, baseline, cost) = measure(&bytes, n, Grouping::Runs);
                        assert_eq!(old, reference);
                        for mode in [Grouping::Histogram, Grouping::Static, Grouping::Adaptive] {
                            let (actual, w, t) = measure(&bytes, n, mode);
                            assert_eq!(actual, reference);
                            assert_eq!(w.decoded, 0);
                            if mode != Grouping::Histogram {
                                assert!(
                                    w.sorted <= baseline.sorted && w.buffered <= baseline.buffered
                                );
                                assert!(
                                    t.peak_bytes <= cost.peak_bytes
                                        && w.read_bytes <= baseline.read_bytes
                                );
                            } else if w.read_bytes > baseline.read_bytes {
                                counts[3] += 1;
                            }
                            if t.tables.parts == 0 {
                                counts[0] += 1;
                                assert_eq!(t.packed_reads, cost.packed_reads);
                                assert_eq!(t.cache_reads, cost.cache_reads);
                            } else {
                                counts[1 + t.tables.replayed as usize] += 1;
                                assert_eq!(t.tables.avoided, cost.active_runs);
                                assert_eq!(
                                    t.tables.provisional,
                                    t.tables.replayed * cost.active_runs
                                );
                                assert_eq!(t.tables.rows, n as u64);
                                assert_eq!(t.tables.keys, d as u64);
                                assert_eq!(t.tables.writes, t.cache_reads);
                                assert_eq!(t.refills + t.active_runs + w.sorted, 0);
                            }
                        }
                    }
                }
            }
        }
    }
    assert!(counts.into_iter().all(|n| n > 0));
}

#[test]
fn literal_mass_can_reach_the_largest_byte_without_overflow() {
    let mut ranks = vec![0u8; 256];
    ranks[255] = 1;
    for private in [false, true] {
        let bytes = sample(vec![0, 3], &ranks, true, private);
        let (actual, _, t) = measure(&bytes, 256, Grouping::Adaptive);
        assert_eq!(actual, [(0, 255), (3, 1)]);
        assert_eq!(t.tables.writes - t.tables.bins, 2);
        assert_eq!(t.tables.replayed, 0);
    }
}

#[test]
fn admission_uses_the_observed_descents_only_when_needed() {
    for reverse in [true, false] {
        let ranks: Vec<_> = (0..128)
            .map(|i| if reverse { 31 - i / 4 } else { i / 4 })
            .collect();
        let labels = (0..32).map(|i| i * 257).collect();
        let bytes = sample(labels, &ranks, true, true);
        let (_, _, early) = measure(&bytes, 128, Grouping::Static);
        assert_eq!(early.tables.parts, 0);
        let (_, _, actual) = measure(&bytes, 128, Grouping::Adaptive);
        assert_eq!(actual.tables.parts, u64::from(reverse));
        assert_eq!(actual.tables.replay_reads, 45 * u64::from(reverse));
    }
}

#[test]
fn preliminary_heads_must_fit_even_when_retired() {
    let labels = vec![0, 1, 2, 3];
    for n in [5, 6] {
        let bytes = sample(labels.clone(), &[3, 1, 0, 1, 2, 3][..n], false, false);
        let (_, old, tournament) = measure(&bytes, n, Grouping::Runs);
        let (_, actual, choice) = measure(&bytes, n, Grouping::Adaptive);
        assert_eq!(tournament.active_runs, 3);
        assert_eq!(choice.tables.parts, u64::from(n == 6));
        assert_eq!(choice.tables.provisional, 3 * u64::from(n == 6));
        assert_eq!(actual.buffered, old.buffered);
    }
}
