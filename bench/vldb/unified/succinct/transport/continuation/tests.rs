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
        delay,
        budget: 1 << 20,
    }
}

fn verify(
    rel: &Relation,
    sorted: &[Triple],
    plan: Plan,
    prefix: &[u64],
    stop: usize,
) -> ([u64; 8], Work) {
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
