//! The mandatory join pays for every surviving root exactly once.
use super::*;

fn fixed(p: u64, group: u8) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), id(90)], 0, group)
}

fn count(
    graph: &Meter,
    mandatory: &[Spoke],
    optional: &[Spoke],
    mode: Mode,
    check: &dyn Fn(),
) -> (u64, Work) {
    let mut work = Work::default();
    let total = route::count(
        &Star {
            graph,
            mandatory,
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
fn aliases_failed_groups_and_maximum_mandatory_key() {
    let end = u64::MAX;
    let graph = Meter::new(&[
        [1, 10, 90],
        [2, 10, 90],
        [3, 10, 90],
        [5, 10, 90],
        [end, 10, 90],
        [1, 11, 91],
        [1, 11, 92],
        [2, 11, 91],
        [4, 11, 91],
        [end, 11, 92],
        [1, 12, 91],
        [1, 12, 92],
        [2, 12, 91],
        [2, 12, 92],
        [3, 12, 91],
        [3, 12, 92],
        [end, 12, 91],
        [end, 12, 92],
        [91, 12, 1],
        [92, 12, 1],
        [93, 12, 1],
        [2, 13, 90],
    ]);
    let optional = [
        outgoing(12, 1),
        fixed(13, 1),
        Spoke::new([Slot::Var(0), id(12), Slot::Var(6)], 0, 2),
        Spoke::new([Slot::Var(8), id(12), Slot::Var(0)], 0, 3),
    ];
    for required in [
        [fixed(10, 0), outgoing(11, 0)],
        [outgoing(11, 0), fixed(10, 0)],
    ] {
        let run = |mode| {
            let (answer, work) = count(&graph, &required, &optional, mode, &|| {});
            assert_eq!(answer, 2 * 2 * 3 + 4 + 2);
            work
        };
        let d = run(Mode::Direct).probes();
        let e = run(Mode::Exceptions).probes();
        let w = run(Mode::Joined);
        assert_eq!((w.joined, w.live, w.meetings, w.corrections), (1, 3, 3, 3));
        assert_eq!((w.unions, w.sources, w.aliases), (1, 2, 1));
        assert_eq!(w.base_probes + 4 * w.live, d);
        assert!(w.probes() <= e && 5 * w.probes() <= 6 * d);
    }
}

#[test]
fn disjoint_mandatory_supports_never_open_optional_streams() {
    let graph = Meter::new(&[
        [1, 10, 90],
        [3, 10, 90],
        [2, 11, 91],
        [4, 11, 91],
        [1, 12, 91],
        [1, 12, 92],
        [3, 12, 91],
        [3, 12, 92],
    ]);
    let run = |mode| {
        let (answer, work) = count(
            &graph,
            &[fixed(10, 0), outgoing(11, 0)],
            &[outgoing(12, 1)],
            mode,
            &|| {},
        );
        assert_eq!(answer, 0);
        work
    };
    let w = run(Mode::Joined);
    assert_eq!((w.live, w.base_probes, w.probes()), (0, 7, 7));
    assert_eq!(w.probes(), run(Mode::Direct).probes());
    assert_eq!(w.probes(), run(Mode::Exceptions).probes());
    let (_, empty) = count(
        &graph,
        &[fixed(10, 0), outgoing(19, 0)],
        &[outgoing(12, 1)],
        Mode::Joined,
        &|| {},
    );
    assert_eq!((empty.probes(), empty.seeks, empty.joined), (2, 0, 0));
}

#[test]
fn failures_after_live_and_rejected_keys_abort_without_fallback() {
    let mut facts: Vec<_> = (1..=30).map(|k| [k, 10, 90]).collect();
    for key in [1, 4, 9, 17, 20] {
        facts.extend([[key, 11, 91], [key, 11, 92]]);
    }
    for key in [1, 9, 17, 23] {
        facts.extend([[key, 12, 91], [key, 12, 92]]);
    }
    let required = [fixed(10, 0), outgoing(11, 0)];
    let optional = [outgoing(12, 1), outgoing(13, 2)];
    let run =
        |graph: &Meter, check: &dyn Fn()| count(graph, &required, &optional, Mode::Joined, check);
    let (answer, w) = run(&Meter::new(&facts), &|| {});
    assert_eq!((answer, w.live, w.meetings, w.corrections), (16, 5, 3, 3));
    for n in 1..=w.probes() {
        let mut g = Meter::new(&facts);
        g.fail = Some(n as u64);
        let e = crate::catching_query_failure(|| Ok(run(&g, &|| {}).0)).unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Storage);
    }
    for n in 1..=w.seeks {
        let g = Meter::new(&facts);
        let interrupt = Interrupt::new();
        let calls = Cell::new(0);
        let e = crate::catching_query_failure(|| {
            Ok(run(&g, &|| {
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
