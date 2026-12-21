//! Use actual backend method calls for the inequality and explicit
//! witness enumeration for the answer. Include a missing unary guard.
use super::*;

fn fixed(p: u64, group: u8) -> Spoke {
    Spoke::new([Slot::Var(0), id(p), id(90)], 0, group)
}

fn verify(facts: &[[u64; 3]], base: Spoke, optional: &[Spoke], answer: u64) -> (u128, u128, Work) {
    let graph = Meter::new(facts);
    let star = Star {
        graph: &graph,
        mandatory: &[base],
        optional,
    };
    let run = |mode| {
        let mut work = Work::default();
        let value = route::count(&star, mode, &mut work, &|| {});
        graph.match_log(&work);
        assert_eq!(value.exact(), answer);
        work
    };
    let d = run(Mode::Direct).probes();
    let e = run(Mode::Exceptions).probes();
    let w = run(Mode::Intersect);
    let eager = run(Mode::Follow);
    coupled(&w, &eager);
    assert!(2 * eager.probes() <= 3 * d.min(e));
    assert!(2 * (w.probes() + eager.credits) <= 3 * e);
    assert_eq!(w.races, 0);
    assert_eq!(w.intersections, usize::from(answer != 0));
    assert!(
        2 * w.probes() <= 3 * d.min(e),
        "{facts:?} {d} {e} {}",
        w.probes()
    );
    (d, e, w)
}

#[test]
fn every_four_key_domain_including_grouped_guards_and_max() {
    let mut trials = 0;
    for radix in [2u64, 3] {
        let base = if radix == 2 {
            fixed(10, 0)
        } else {
            outgoing(10, 0)
        };
        for mut state in 0..(radix * 3).pow(4) {
            let guards = (state % 15) as usize;
            let mut optional = vec![fixed(12, 1); guards];
            let reverse = state % 2 == 1;
            let edge = if reverse {
                Spoke::new([Slot::Var(2), id(11), Slot::Var(0)], 0, 1)
            } else {
                outgoing(11, 1)
            };
            optional.insert(guards / 2, edge);
            let mut facts = Vec::new();
            let mut expected = 0;
            for key in 1..=4 {
                let a = state % radix;
                state /= radix;
                let b = state % 3;
                state /= 3;
                for i in 0..a {
                    facts.push([key, 10, 90 + i]);
                    let mut matches = 0;
                    if guards == 0 || key % 2 == 0 {
                        for _ in 0..b {
                            matches += 1;
                        }
                    }
                    expected += matches.max(1);
                }
                if key % 2 == 0 {
                    facts.push([key, 12, 90]);
                }
                for j in 0..b {
                    facts.push(if reverse {
                        [90 + j, 11, key]
                    } else {
                        [key, 11, 90 + j]
                    });
                }
            }
            verify(&facts, base, &optional, expected);
            for triple in &mut facts {
                for id in triple {
                    if *id == 4 {
                        *id = u64::MAX;
                    }
                }
            }
            verify(&facts, base, &optional, expected);
            trials += 2;
        }
    }
    assert_eq!(trials, 15714);
}

#[test]
fn tight_alternation_and_the_last_unpaired_optional_key() {
    let mut facts: Vec<_> = (1..=4).map(|i| [i, 10, 90]).collect();
    facts.extend((1..4).map(|i| [i, 11, 91]));
    let (d, e, w) = verify(&facts, fixed(10, 0), &[outgoing(11, 1)], 4);
    assert_eq!((d, e, w.probes()), (10, 8, 12));
    assert_eq!(2 * w.probes(), 3 * e);
    // A second seek for MAX after its unit degree would cost 5 against E=3.
    let mut facts = vec![[1, 10, 90], [u64::MAX, 10, 90], [u64::MAX, 11, 91]];
    let (_, e, w) = verify(&facts, fixed(10, 0), &[outgoing(11, 1)], 2);
    assert_eq!((e, w.probes(), w.last_candidates), (3, 4, 1));
    facts.push([u64::MAX, 11, 92]);
    let (_, _, w) = verify(&facts, fixed(10, 0), &[outgoing(11, 1)], 3);
    assert_eq!((w.last_candidates, w.corrections), (1, 1));
    facts.remove(1);
    let (_, _, w) = verify(&facts, fixed(10, 0), &[outgoing(11, 1)], 1);
    assert_eq!((w.last_candidates, w.corrections), (1, 0));
}

#[test]
fn interruption_and_storage_failures_on_both_cursors() {
    let facts = [
        [1, 10, 90],
        [1, 11, 91],
        [1, 11, 92],
        [2, 10, 90],
        [5, 10, 90],
        [5, 11, 91],
        [5, 11, 92],
    ];
    let run = |graph: &Meter, check: &dyn Fn()| {
        let mut work = Work::default();
        let answer = route::count(
            &Star {
                graph,
                mandatory: &[outgoing(10, 0)],
                optional: &[outgoing(11, 1)],
            },
            Mode::Intersect,
            &mut work,
            check,
        );
        (answer.exact(), work)
    };
    let meter = Meter::new(&facts);
    let (answer, work) = run(&meter, &|| {});
    assert_eq!(answer, 5);
    assert_eq!(work.meetings, 2);
    meter.match_log(&work);
    for n in 1..=work.probes() {
        let mut graph = Meter::new(&facts);
        graph.fail = Some(n as u64);
        let e = crate::catching_query_failure(|| Ok(run(&graph, &|| {}).0)).unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Storage);
    }
    for n in 1..=work.seeks {
        let calls = Cell::new(0);
        let interrupt = Interrupt::new();
        let e = crate::catching_query_failure(|| {
            Ok(run(&meter, &|| {
                calls.set(calls.get() + 1);
                if calls.get() == n {
                    interrupt.cancel();
                }
                interrupt.check();
            })
            .0)
        })
        .unwrap_err();
        assert_eq!(e.kind, QueryErrorKind::Cancelled);
    }
}

#[test]
fn a_corrected_overflow_stays_pending_until_the_final_product() {
    let huge = Wide {
        sizes: [0, 1 << 32, 1 << 32, 0, 0, 0],
        broken: None,
    };
    let mut work = Work::default();
    let answer = route::count(
        &Star {
            graph: &huge,
            mandatory: &[outgoing(1, 0)],
            optional: &[outgoing(2, 1)],
        },
        Mode::Intersect,
        &mut work,
        &|| {},
    );
    assert_eq!(
        (work.intersections, work.meetings, work.corrections),
        (1, 1, 1)
    );
    assert_eq!(answer.times(Mass::ZERO).exact(), 0);
    let e = crate::catching_query_failure(|| Ok(answer.exact())).unwrap_err();
    assert!(e.to_string().contains("aggregate count overflow"));
}
