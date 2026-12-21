//! One retained head per posting. Duplicate domains share degrees but
//! independent leaves retain all assignments.
use super::*;

fn fixed(p: u64, group: u8) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), id(90)], 0, group)
}

fn run(graph: &Meter, mode: Mode, optional: &[Spoke], check: &dyn Fn()) -> (u64, Work) {
    let mut work = Work::default();
    let total = route::count(
        &Star {
            graph,
            mandatory: &[fixed(10, 0)],
            optional,
        },
        mode,
        &mut work,
        check,
    );
    graph.match_log(&work);
    (total.exact(), work)
}

#[test]
fn failed_groups_aliases_and_opposite_orientations() {
    let high = u64::MAX;
    let graph = Meter::new(&[
        [1, 10, 90],
        [2, 10, 90],
        [3, 10, 90],
        [high, 10, 90],
        [1, 11, 91],
        [1, 11, 92],
        [2, 11, 91],
        [2, 11, 92],
        [high, 11, 91],
        [high, 11, 92],
        [92, 11, 1],
        [93, 11, 1],
        [94, 11, 1],
        [92, 11, 3],
        [93, 11, 3],
        [2, 12, 90],
    ]);
    let optional = [
        outgoing(11, 1),
        fixed(12, 1),
        Spoke::new([Slot::Var(0), id(11), Slot::Var(6)], 0, 2),
        Spoke::new([Slot::Var(8), id(11), Slot::Var(0)], 0, 3),
    ];
    let forced = |mode| {
        let (answer, w) = run(&graph, mode, &optional, &|| {});
        assert_eq!(answer, 6 + 4 + 2 + 2);
        w
    };
    let d = forced(Mode::Direct).probes();
    let e = forced(Mode::Exceptions).probes();
    let w = forced(Mode::Union);
    assert_eq!((w.unions, w.sources, w.aliases, w.meetings), (1, 2, 1, 4));
    assert_eq!(w.corrections, 4);
    assert!(4 * w.probes() <= 7 * d && 2 * w.probes() <= 3 * e);
}

#[test]
fn gaps_and_failed_calls_after_a_nonempty_prefix() {
    let mut facts: Vec<_> = (1..=30).map(|k| [k, 10, 90]).collect();
    for (p, keys) in [(11, [1, 4, 9]), (12, [2, 4, 10]), (13, [5, 9, 20])] {
        for key in keys {
            facts.extend([[key, p, 91], [key, p, 92]]);
        }
    }
    // Predicate 14 exists syntactically but has no support.
    let optional = [
        outgoing(11, 1),
        outgoing(12, 2),
        outgoing(13, 3),
        outgoing(14, 4),
    ];
    let (answer, w) = run(&Meter::new(&facts), Mode::Union, &optional, &|| {});
    assert_eq!(answer, 41);
    assert_eq!(w.meetings, 7);
    assert_eq!(w.corrections, 7);
    assert_eq!(w.sources, 4);
    for n in 1..=w.probes() {
        let mut bad = Meter::new(&facts);
        bad.fail = Some(n as u64);
        let e = crate::catching_query_failure(|| Ok(run(&bad, Mode::Union, &optional, &|| {}).0))
            .unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Storage);
    }
    for n in 1..=w.seeks {
        let calls = Cell::new(0);
        let interrupt = Interrupt::new();
        let g = Meter::new(&facts);
        let e = crate::catching_query_failure(|| {
            Ok(run(&g, Mode::Union, &optional, &|| {
                calls.set(calls.get() + 1);
                if calls.get() == n {
                    interrupt.cancel()
                }
                interrupt.check()
            })
            .0)
        })
        .unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Cancelled);
    }
}

#[test]
fn all_optional_domains_ending_at_the_maximum_key_need_no_terminal_seek() {
    let max = u64::MAX;
    let facts = [[1, 10, 90], [max, 10, 90], [max, 11, 91], [max, 12, 91]];
    let graph = Meter::new(&facts);
    let optional = [outgoing(11, 1), outgoing(12, 2)];
    let (answer, w) = run(&graph, Mode::Union, &optional, &|| {});
    let (_, e) = run(&graph, Mode::Exceptions, &optional, &|| {});
    assert_eq!((answer, w.meetings, w.corrections), (2, 1, 0));
    assert_eq!(e.probes(), 5);
    assert!(2 * w.probes() <= 3 * e.probes());
}
