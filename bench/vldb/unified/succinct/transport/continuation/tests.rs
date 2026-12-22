use super::super::super::{bands::Moved, tests::sorted, Orientation, Shape};
use super::*;
use crate::contract::Index;

const SPO: Order = [0, 1, 2];
const PSO: Order = [1, 0, 2];
const MAX: u64 = u64::MAX;

fn input(mixed: bool) -> Vec<Triple> {
    let mut rows = Vec::new();
    for i in 0..521 {
        let s = if i == 520 { MAX } else { 13 * i };
        for p in [0, 73, MAX] {
            if p == 73 && i % 3 != 0 || p == MAX && i % 7 == 0 {
                continue;
            }
            let active = !mixed || p == 0 && i % 3 == 0 || p == MAX && i % 5 == 0;
            if active {
                for j in 0..16 {
                    let o = if j == 15 { MAX } else { 11_000 * j };
                    rows.extend([[s, p, o]; 2]);
                }
            }
            if !active || (mixed && i % 2 != 0) {
                for j in 0..=i % 3 {
                    rows.push([s, p, 22_001 + 6 * i + j + 3 * (p % 3)]);
                }
            }
        }
    }
    rows.sort_unstable();
    rows
}

fn build(input: &[Triple], local: bool, signed: bool) -> Relation {
    let axis = if local {
        Orientation::Local {
            toll: 0,
            guard: false,
        }
    } else {
        Orientation::Detached {
            toll: 0,
            guard: false,
        }
    };
    let mut bytes = Vec::new();
    let forest = signed.then_some("cover");
    Relation::residual::<u32>(
        input,
        None,
        vec![],
        None,
        "off",
        None,
        Shape { axis, forest },
    )
    .write(&mut bytes)
    .unwrap();
    let rel = Relation::open(&bytes).unwrap();
    assert_eq!(rel.forest.is_some(), signed);
    assert!(rel.bands.is_detached());
    rel
}

fn plan(order: Order, delay: bool) -> Plan {
    Plan {
        order,
        bounds: (0, None),
        delay: u32::from(delay),
        source: Source::Scalar,
        window: WindowMode::Off,
        budget: 1 << 20,
    }
}

fn verify(
    rel: &Relation,
    sorted: &[Triple],
    plan: Plan,
    prefix: &[u64],
    stop: usize,
) -> ([u64; 28], Work) {
    let [a, b, _] = plan.order;
    let (lo, hi) = plan.bounds;
    let field = if prefix.is_empty() { a } else { b };
    let expected: Vec<_> = sorted
        .iter()
        .copied()
        .filter(|r| {
            (prefix.is_empty() || prefix[0] == r[a])
                && lo <= r[field]
                && hi.is_none_or(|end| r[field] < end)
        })
        .take(stop)
        .collect();
    let mut out = vec![];
    let mut w = Work::default();
    let cap = plan.budget * 4;
    let stats = rel
        .frontier_scan(plan, prefix, &mut w, &mut |t| {
            out.push(t);
            out.len() < stop
        })
        .unwrap();
    assert_eq!(w.decoded as usize, out.len(), "continuation replayed rows");
    assert_eq!(out, expected);
    assert!(stats[7] <= cap as u64);
    (stats, w)
}

#[test]
fn sparse_frontier_continues_signed_and_unsigned_rows_after_first_group() {
    for signed in [false, true] {
        for (mixed, local) in [(false, false), (true, false), (true, true)] {
            let rows = input(mixed);
            let rel = build(&rows, local, signed);
            assert!(matches!(rel.bands.moved(), Some(Moved::Local)) == local);
            for order in [SPO, PSO] {
                let reference = sorted(&rows, order);
                let mut prefixes = vec![vec![]];
                if order == PSO {
                    prefixes.extend([0, 73, 74, MAX].map(|x| vec![x]));
                }
                for prefix in prefixes {
                    for bounds in [
                        (0, None),
                        (1, Some(1)),
                        (17, Some(2511)),
                        (MAX, None),
                        (1, Some(MAX)),
                    ] {
                        for delay in [false, true] {
                            for stop in [1, 31, 16_384, usize::MAX] {
                                let mut cfg = plan(order, delay);
                                cfg.bounds = bounds;
                                verify(&rel, &reference, cfg, &prefix, stop);
                            }
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn untouched_predicates_have_no_initialization_or_replay() {
    let rows = input(true);
    let rel = build(&rows, false, true);
    let reference = sorted(&rows, SPO);
    let (short, w) = verify(&rel, &reference, plan(SPO, true), &[], 1);
    assert_eq!(short[..7], [1, 1, 0, 0, 0, 0, 0]);
    assert_eq!(w.sorted, 0);
    let (early, _) = verify(&rel, &reference, plan(SPO, false), &[], 1);
    assert_eq!(early[..3], [1, 0, 1]);
    assert!(early[3] > 0 && early[4] > 0);
    let (all, accelerated) = verify(&rel, &reference, plan(SPO, true), &[], usize::MAX);
    assert_eq!(all[..3], [3, 3, 3]);
    assert_eq!(all[3], early[3] * 3);
    assert_eq!(all[6], 0);
    let mut baseline = Work::default();
    rel.scalar(SPO, &[], 0, None, &mut baseline, &mut |_| true);
    assert!(
        accelerated.read_bytes < baseline.read_bytes,
        "{accelerated:?} vs {baseline:?}"
    );
    let pso = sorted(&rows, PSO);
    let (one, _) = verify(&rel, &pso, plan(PSO, true), &[73], usize::MAX);
    assert_eq!(one[..3], [1, 1, 1]);
    assert_eq!(one[4], 0);
}

#[test]
fn insufficient_heap_space_declines_once_and_never_replays() {
    let rows = input(false);
    let rel = build(&rows, false, true);
    let reference = sorted(&rows, PSO);
    let mut w = Work::default();
    let mut cfg = plan(PSO, false);
    cfg.budget = 0;
    assert_eq!(rel.frontier_scan(cfg, &[], &mut w, &mut |_| panic!()), None);
    assert_eq!(w, Work::default());
    let mut clipped = 0;
    for budget in 10..=128 {
        let mut cfg = plan(PSO, true);
        cfg.budget = budget;
        let (stats, _) = verify(&rel, &reference, cfg, &[0], 311);
        if stats[6] > 0 {
            clipped += 1;
            assert_eq!(stats[6], 1);
            assert_eq!(stats[4], 0);
            assert_eq!(stats[2], 1);
        } else {
            assert!(stats[4] > 0);
        }
    }
    assert!((1..119).contains(&clipped));
}

#[test]
fn online_signed_support_has_bounded_lookahead_and_charges_each_advance() {
    let rows = input(true);
    let rel = build(&rows, false, true);
    for order in [SPO, PSO] {
        let reference = sorted(&rows, order);
        let mut prefixes = vec![vec![]];
        if order == PSO {
            prefixes.extend([0, 73, 74, MAX].map(|x| vec![x]));
        }
        for source in [Source::Stream, Source::Staged] {
            for prefix in &prefixes {
                for bounds in [
                    (0, None),
                    (1, Some(1)),
                    (17, Some(2511)),
                    (MAX, None),
                    (1, Some(MAX)),
                ] {
                    for delay in [0, 1, u32::MAX] {
                        for stop in [1, 31, 513, usize::MAX] {
                            let mut cfg = plan(order, false);
                            cfg.source = source;
                            cfg.delay = delay;
                            cfg.bounds = bounds;
                            let (stats, w) = verify(&rel, &reference, cfg, prefix, stop);
                            assert!(stats[9] <= w.read_bytes);
                            assert!(stats[8] <= w.decoded);
                            if delay == u32::MAX {
                                assert_eq!(stats[1], stats[8]);
                                assert_eq!(stats[2], 0);
                            }
                            if order == PSO {
                                assert_eq!((stats[10], stats[12]), (0, 0));
                            } else {
                                let mut seen = reference
                                    .iter()
                                    .filter(|r| {
                                        r[0] >= bounds.0 && bounds.1.is_none_or(|h| r[0] < h)
                                    })
                                    .take(stop)
                                    .map(|r| r[0])
                                    .collect::<Vec<_>>();
                                seen.dedup();
                                let first =
                                    usize::from(source == Source::Staged && !seen.is_empty());
                                let prepared = stats[10] as usize + first;
                                assert!((seen.len()..=seen.len() + 63).contains(&prepared));
                                if stop == 1 && source == Source::Staged {
                                    assert_eq!((stats[10], stats[12]), (0, 0));
                                }
                            }
                        }
                    }
                }
            }
        }
    }
    let first = sorted(&rows, SPO);
    let mut cfg = plan(SPO, true);
    cfg.source = Source::Stream;
    let (full, work) = verify(&rel, &first, cfg, &[], usize::MAX);
    assert_eq!(full[10], 521);
    assert!(full[11] > 0 && full[12] > 0);
    let (ordinary, control) = verify(&rel, &first, plan(SPO, true), &[], usize::MAX);
    assert_eq!(ordinary[..7], full[..7]);
    assert!(full[9] < ordinary[9], "{full:?} vs {ordinary:?}");
    assert_eq!(work.read_bytes - full[9], control.read_bytes - ordinary[9]);
    let mut denied = plan(SPO, false);
    denied.source = Source::Stream;
    denied.budget = full[12] as usize / 4;
    let mut w = Work::default();
    assert!(rel
        .frontier_scan(denied, &[], &mut w, &mut |_| panic!())
        .is_none());
    assert_eq!(w, Work::default());
}

#[test]
fn online_programs_recover_sparse_and_shared_atoms_across_two_predicate_words() {
    let mut rows = Vec::new();
    for s in 0..195 {
        for p in 0..71 {
            let keep = match p % 6 {
                0 => true,
                1 => s % 17 != 1,
                2 => s % 13 == 1,
                3 => s % 3 == 0 || (67..151).contains(&s),
                _ => (s * 37 + 13 * p) % 127 < 19,
            };
            if keep {
                rows.push([s, p, 0]);
            }
        }
    }
    let mut expected = sorted(&rows, PSO);
    let mut triples: Vec<_> = expected
        .drain(..)
        .enumerate()
        .map(|(i, [s, p, _])| (s as usize, p as usize, i))
        .collect();
    triples.sort_unstable();
    for mode in ["direct", "positive", "strip", "cover"] {
        let rel = Relation::residual::<u32>(
            &rows,
            None,
            vec![],
            None,
            "off",
            None,
            Shape {
                axis: Orientation::Rows,
                forest: Some(mode),
            },
        );
        let f = rel.forest.as_ref().unwrap();
        for band in [
            0..1,
            0..195,
            3..131,
            63..129,
            64..132,
            65..69,
            129..195,
            137..137,
        ] {
            let mut w = Work::default();
            let mut got = vec![];
            let mut target: Vec<_> = triples
                .iter()
                .copied()
                .filter(|r| band.contains(&r.0))
                .collect();
            let [prepared, _] = f.subject_groups(&rel, band.clone(), &mut w, &mut |s, p, r, _| {
                got.push((s, p, r));
                true
            });
            assert_eq!(prepared as usize, band.len());
            assert_eq!(got, target);
            for stop in [1, 64, 2731] {
                let mut prefix = vec![];
                let [peek, _] = f.subject_groups(&rel, band.clone(), &mut w, &mut |s, p, r, _| {
                    prefix.push((s, p, r));
                    prefix.len() < stop
                });
                assert_eq!(prefix, target[..stop.min(target.len())]);
                if let Some((s, _, _)) = prefix.last().copied() {
                    assert!((s + 1 - band.start..=s + 64 - band.start).contains(&(peek as usize)));
                }
            }
            got.clear();
            for p in 0..71 {
                let (more, _) =
                    f.predicate_groups(&rel, p, band.clone(), &mut w, &mut |s, p, r, _| {
                        got.push((s, p, r));
                        true
                    });
                assert!(more);
            }
            target.sort_unstable_by_key(|&(s, p, _)| (p, s));
            assert_eq!(got, target);
        }
    }
}

#[test]
fn interleaved_retained_credit_is_conserved_across_all_predicates_and_cap_fallback() {
    let rows = input(true);
    for (signed, local) in [(true, false), (false, true)] {
        let rel = build(&rows, local, signed);
        for order in [SPO, PSO] {
            let reference = sorted(&rows, order);
            for window in [
                WindowMode::Fixed,
                WindowMode::Credit,
                WindowMode::Cached,
                WindowMode::Ranked,
            ] {
                for budget in [64, 128, 1024, 1 << 20] {
                    for stop in [1, 65, 300, 1024, usize::MAX] {
                        let mut cfg = plan(order, true);
                        cfg.source = if budget < 256 {
                            Source::Scalar
                        } else {
                            Source::Staged
                        };
                        cfg.window = window;
                        cfg.budget = budget;
                        let (metrics, w) = verify(&rel, &reference, cfg, &[], stop);
                        let [windows, loaded, consumed, retained, largest]: [u64; 5] =
                            metrics[15..20].try_into().unwrap();
                        assert!(consumed <= retained && retained <= w.decoded);
                        assert!(loaded >= consumed && loaded >= largest);
                        if window == WindowMode::Ranked {
                            assert!(metrics[14] * 4 <= metrics[21]);
                        }
                        if window != WindowMode::Fixed {
                            assert!(loaded - consumed <= retained);
                            if stop <= 65 {
                                assert_eq!(loaded, 0);
                            }
                        }
                        if stop == usize::MAX {
                            assert_eq!(loaded, consumed);
                            if budget >= 1024 && window != WindowMode::Ranked {
                                assert!(windows > 0);
                            }
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn prepaid_prefix_regret_charges_mask_growth_support_setup_and_unobserved_packets() {
    let mut rows = Vec::new();
    let mut seed = 7;
    for s in 0..1801 {
        for p in 0..3 {
            if p == 1 && s % 7 == 0 || p == 2 && s % 3 != 0 {
                continue;
            }
            if (p + s) % 5 == 0 {
                for v in [0, 40_000, 80_000, 120_000, 160_000, 200_000, 240_000, MAX] {
                    rows.push([s, p, v]);
                }
            }
            if (s + p) % 25 == 0 {
                continue;
            }
            for _ in 0..(1 + (s * 13 + p * 5) % 11) {
                seed = seed * 16387 % 262_147;
                rows.push([s, p, seed]);
            }
        }
    }
    rows.sort_unstable();
    let mut packets = 0;
    let mut denied = 0;
    for (local, signed) in [(false, true), (true, false)] {
        let index = build(&rows, local, signed);
        for order in [SPO, PSO] {
            let reference = sorted(&rows, order);
            for budget in [256, 8192, 1 << 20] {
                for stop in [1, 31, 511, 2048, 7777, usize::MAX] {
                    let setup = |mode| {
                        let mut options = plan(order, true);
                        options.window = mode;
                        options.source = Source::Staged;
                        options.budget = budget;
                        options
                    };
                    let (plain, base) =
                        verify(&index, &reference, setup(WindowMode::Off), &[], stop);
                    for mode in [WindowMode::Prepaid, WindowMode::Refund] {
                        let (m, w) = verify(&index, &reference, setup(mode), &[], stop);
                        let (spent, bound, redeemed) = (m[14] + m[23], m[24], m[25]);
                        let floor = m[21];
                        assert_eq!(m[..7], plain[..7]);
                        assert_eq!(m[8..13], plain[8..13]);
                        assert_eq!(base.decoded, w.decoded);
                        assert!(m[23] <= bound && redeemed <= floor && floor <= base.read_bytes);
                        assert!(spent <= redeemed + floor / 4);
                        assert!(
                            w.read_bytes + redeemed <= base.read_bytes + spent,
                            "{base:?}, {w:?}, {m:?}"
                        );
                        assert!(4 * w.read_bytes <= 5 * base.read_bytes);
                        assert!(m[16] - m[17] <= m[18]);
                        if mode == WindowMode::Prepaid {
                            assert_eq!(redeemed, 0);
                        }
                        packets += m[15];
                        denied += m[20];
                    }
                }
            }
        }
    }
    assert!(packets > 0, "an unexercised upper bound proves nothing");
    assert!(denied > 0);
}

mod report;
