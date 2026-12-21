//! The mandatory join supplies an independent next key. A missed
//! degree can be retried there without seeking at the current key.
use super::*;

fn fixed(p: u64) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), id(90)], 0, 0)
}

fn measure(star: &Star<'_, Meter>, expected: u64, mode: Mode, check: &dyn Fn()) -> Work {
    let mut work = Work::default();
    let total = route::count(star, mode, &mut work, check);
    assert_eq!(total.exact(), expected);
    star.graph.match_log(&work);
    work
}

fn compare(star: &Star<'_, Meter>, rows: u64) -> (Work, Work, Work, Work) {
    let run = |mode| measure(star, rows, mode, &|| {});
    let a = run(Mode::DeferPacked);
    let b = run(Mode::Defer);
    let d = run(Mode::DirectPacked);
    let w = run(Mode::JoinedPacked);
    let eager = run(Mode::FollowPacked);
    let direct = run(Mode::Direct);
    let ordered = run(Mode::Joined);
    for (delay, join, plain) in [(&a, &w, &d), (&b, &ordered, &direct)] {
        assert_eq!(
            (
                delay.live,
                delay.meetings,
                delay.repeated,
                delay.corrections
            ),
            (join.live, join.meetings, join.repeated, join.corrections)
        );
        let common = join.base_probes;
        assert_eq!(delay.base_probes, common);
        assert_eq!(
            delay.initial_reads,
            if delay.live > 0 {
                (delay.sources / 2) as u128
            } else {
                0
            }
        );
        assert_eq!(delay.deferred_misses, delay.point_reads - delay.point_hits);
        assert_eq!(delay.counts, join.counts + delay.deferred_misses);
        assert!(delay.seeks + delay.point_hits <= join.seeks);
        assert!(2 * delay.probes() <= 3 * plain.probes().min(join.probes()));
        assert!(2 * (delay.probes() - common) <= 3 * (join.probes() - common));
    }
    assert_eq!(a.probes() - a.base_probes, b.probes() - b.base_probes);
    (a, d, w, eager)
}

#[test]
fn zero_one_and_late_misses_keep_aliases_groups_and_held_heads() {
    let end = u64::MAX;
    let optional = [
        outgoing(20, 1),
        Spoke::new([Slot::Var(0), id(20), Slot::Var(7)], 0, 1),
        outgoing(21, 2),
        outgoing(22, 3),
        outgoing(23, 3),
    ];
    for size in 0..=4 {
        // One high pending head must not suppress the next point
        // target when every other posting has missed.
        let mut facts = vec![[6, 10, 90], [7, 11, 90], [end, 20, 101], [end, 20, 102]];
        for k in [1, 2, 3, end].into_iter().take(size) {
            facts.extend([[k, 10, 90], [k, 11, 90]]);
        }
        for k in [2, 3] {
            facts.extend([[k, 21, 100], [k, 21, 101], [k, 22, 100], [k, 22, 101]]);
        }
        facts.push([3, 23, 100]);
        let graph = Meter::new(&facts);
        let star = Star {
            graph: &graph,
            mandatory: &[fixed(10), fixed(11)],
            optional: &optional,
        };
        let (a, _, _, _) = compare(&star, [0, 1, 3, 7, 11][size]);
        assert_eq!((a.sources, a.aliases), (4, 1));
        assert_eq!(a.live, size as u128);
        if size == 4 {
            assert!(a.point_hits > 0 && a.deferred_misses > 0);
        }
    }
}

#[test]
fn late_alignment_across_every_small_ternary_degree_pair() {
    let keys = [1, 3, u64::MAX];
    for state in 0..3u64.pow(6) {
        let mut facts = vec![[2, 20, 90], [4, 21, 90]];
        let mut expected = 0;
        for (i, key) in keys.into_iter().enumerate() {
            facts.extend([[key, 10, 90], [key, 11, 90]]);
            let mut weight = 1;
            for j in 0..2u32 {
                let degree = state / 3u64.pow(2 * i as u32 + j) % 3;
                weight *= degree.max(1);
                for x in 0..degree {
                    facts.push([key, 20 + u64::from(j), 91 + x]);
                }
            }
            expected += weight;
        }
        let graph = Meter::new(&facts);
        let star = Star {
            graph: &graph,
            mandatory: &[fixed(10), fixed(11)],
            optional: &[outgoing(20, 1), outgoing(21, 2)],
        };
        compare(&star, expected);
    }
}

#[test]
fn alternating_heavy_repetitions_and_order_cheaper_by_one() {
    for width in 1..=14 {
        let arms: Vec<_> = (0..width)
            .map(|i| outgoing(20 + i, (i + 1) as u8))
            .collect();
        for near in [false, true] {
            let mut facts = Vec::new();
            let mut rows = 0;
            for k in 1..=16 {
                let key = k * 4;
                facts.extend([[key, 10, 90], [key, 11, 90]]);
                let heavy = if near {
                    k % 2 == 0 && k < 16
                } else {
                    k % 2 == 1
                };
                rows += if heavy { 3u64.pow(width as u32) } else { 1 };
                for i in 0..width {
                    for value in 100..103 {
                        if heavy {
                            facts.push([key, 20 + i, value]);
                        } else if !near {
                            facts.push([key + 1, 20 + i, value]);
                        }
                    }
                }
            }
            let graph = Meter::new(&facts);
            let star = Star {
                graph: &graph,
                mandatory: &[fixed(10), fixed(11)],
                optional: &arms,
            };
            let (a, d, w, eager) = compare(&star, rows);
            if near {
                assert_eq!(w.probes() + u128::from(width), d.probes());
                assert!(a.probes() > w.probes());
            } else {
                assert!(a.probes() < eager.probes());
                if width == 1 {
                    assert_eq!(
                        (a.probes(), d.probes(), w.probes(), eager.probes()),
                        (26, 18, 26, 34)
                    );
                }
            }
        }
    }
}

#[test]
fn weighted_mandatory_rows_and_every_storage_or_cancellation_boundary() {
    let mut facts = Vec::new();
    for k in 1..=6 {
        facts.extend([[k, 10, 90], [k, 11, 91], [k, 11, 92]]);
        if k <= 5 {
            facts.extend([[k, 20, 93], [k, 20, 94]]);
        }
        if k == 3 {
            facts.extend([[k, 21, 93], [k, 21, 94]]);
        }
    }
    let graph = Meter::new(&facts);
    let live = |graph: &Meter, check: &dyn Fn()| {
        let star = Star {
            graph,
            mandatory: &[fixed(10), outgoing(11, 0)],
            optional: &[outgoing(20, 1), outgoing(21, 2)],
        };
        measure(&star, 26, Mode::DeferPacked, check)
    };
    let polls = Cell::new(0);
    let work = live(&graph, &|| polls.set(polls.get() + 1));
    assert_eq!((work.root_requests, work.live), (0, 6));
    assert!(work.point_hits > 0 && work.deferred_misses > 0);
    for at in 1..=work.probes() {
        let mut broken = Meter::new(&facts);
        broken.fail = Some(at as u64);
        let e = crate::catching_query_failure(|| Ok(live(&broken, &|| {}).live)).unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Storage);
    }
    for at in 1..=polls.get() {
        let snapshot = Meter::new(&facts);
        let interrupt = Interrupt::new();
        let calls = Cell::new(0);
        let error = crate::catching_query_failure(|| {
            Ok(live(&snapshot, &|| {
                calls.set(calls.get() + 1);
                if calls.get() == at {
                    interrupt.cancel()
                }
                interrupt.check()
            })
            .live)
        })
        .unwrap_err();
        assert_eq!(error.kind, QueryErrorKind::Cancelled);
    }
}
