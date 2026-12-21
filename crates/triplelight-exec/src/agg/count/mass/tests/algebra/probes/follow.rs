//! Pair every point read with the ordered trace it replaces.
use super::*;

fn fixed(p: u64) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), id(90)], 0, 0)
}

fn compare(facts: &[[u64; 3]], base: &[Spoke], optional: &[Spoke], expected: u64) -> Work {
    let graph = Meter::new(facts);
    let star = Star {
        graph: &graph,
        mandatory: base,
        optional,
    };
    let run = |mode| {
        let mut work = Work::default();
        let total = route::count(&star, mode, &mut work, &|| {});
        assert_eq!(total.exact(), expected);
        graph.match_log(&work);
        work
    };
    let direct = run(Mode::Direct).probes();
    let exceptions = run(Mode::Exceptions).probes();
    let ordered = run(Mode::Joined);
    let eager = run(Mode::Follow);
    coupled(&ordered, &eager);
    let n = base.len() as u128;
    let m = optional.len() as u128;
    let q = eager.sources.max(1) as u128;
    assert!((n + m) * eager.probes() <= (n + m).max(n + 2 * q) * direct);
    assert!(2 * eager.probes() <= 3 * exceptions);
    if n == 1 {
        assert!(2 * (ordered.probes() + eager.credits) <= 3 * exceptions);
    } else {
        assert!(2 * (n + q) * eager.probes() <= (2 * n + 3 * q) * ordered.probes());
    }
    eager
}

#[test]
fn alternating_gaps_spend_the_previous_alignment() {
    for q in 1..=14u64 {
        let optional: Vec<_> = (0..q).map(|p| outgoing(20 + p, 1)).collect();
        for dense in [false, true] {
            let mut facts = Vec::new();
            for k in 1..=12 {
                facts.extend([[k, 10, 90], [k, 11, 90]]);
                if dense || k % 2 == 1 {
                    for p in 0..q {
                        facts.push([k, 20 + p, 91]);
                    }
                }
            }
            let w = compare(&facts, &[fixed(10), fixed(11)], &optional, 12);
            let q = u128::from(q);
            assert_eq!(w.point_hits, if dense { 11 * q } else { 0 });
            assert_eq!(w.point_reads, if dense { 11 * q } else { 6 * q });
            assert_eq!(
                w.probes(),
                w.base_probes + if dense { 13 * q } else { 19 * q }
            );
        }
    }
}

#[test]
fn skipped_optional_shared_meeting_and_missing_max() {
    let mut facts = vec![
        [1, 10, 90],
        [3, 10, 90],
        [4, 10, 90],
        [5, 10, 90],
        [2, 11, 91],
        [3, 11, 91],
        [4, 11, 91],
        [u64::MAX, 11, 91],
        [u64::MAX, 11, 92],
    ];
    let w = compare(&facts, &[fixed(10)], &[outgoing(11, 1)], 4);
    assert_eq!(
        (w.credits, w.point_reads, w.point_hits, w.last_candidates),
        (1, 3, 2, 1)
    );
    facts.extend([
        [3, 12, 91],
        [4, 12, 91],
        [u64::MAX, 12, 91],
        [u64::MAX, 10, 90],
    ]);
    let w = compare(&facts, &[fixed(10)], &[outgoing(11, 1), outgoing(12, 2)], 6);
    assert!(w.credits > 1 && w.point_reads > w.point_hits && w.point_hits > 0);
    assert_eq!(w.corrections, 1);
}

#[test]
fn late_miss_checks_storage_and_cancellation() {
    let facts = [
        [1, 10, 90],
        [2, 10, 90],
        [3, 10, 90],
        [4, 10, 90],
        [1, 11, 91],
        [1, 11, 92],
        [2, 11, 91],
        [4, 11, 91],
        [1, 12, 91],
        [2, 12, 91],
    ];
    let optional = [outgoing(11, 1), outgoing(12, 2)];
    for width in [1, 2] {
        let run = |graph: &Meter, check: &dyn Fn()| {
            let mut work = Work::default();
            let total = route::count(
                &Star {
                    graph,
                    mandatory: &[fixed(10)],
                    optional: &optional[..width],
                },
                Mode::Follow,
                &mut work,
                check,
            );
            graph.match_log(&work);
            assert_eq!(total.exact(), 5);
            work
        };
        let polls = Cell::new(0);
        let work = run(&Meter::new(&facts), &|| polls.set(polls.get() + 1));
        assert!(work.point_reads > work.point_hits && work.point_hits > 0);
        for at in 1..=work.probes() {
            let mut graph = Meter::new(&facts);
            graph.fail = Some(at as u64);
            let error = crate::catching_query_failure(|| Ok(run(&graph, &|| {})))
                .err()
                .unwrap();
            assert_eq!(error.kind, QueryErrorKind::Storage);
        }
        for at in 1..=polls.get() {
            let graph = Meter::new(&facts);
            let calls = Cell::new(0);
            let interrupt = Interrupt::new();
            let error = crate::catching_query_failure(|| {
                Ok(run(&graph, &|| {
                    calls.set(calls.get() + 1);
                    if calls.get() == at {
                        interrupt.cancel()
                    }
                    interrupt.check();
                }))
            })
            .err()
            .unwrap();
            assert_eq!(error.kind, QueryErrorKind::Cancelled);
        }
    }
}
