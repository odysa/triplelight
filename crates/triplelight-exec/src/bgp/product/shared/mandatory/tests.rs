use super::*;
use crate::bgp::sorted_probe_tests::Triples;
use Slot::{Const, Var};

mod bags;
mod cutoff;

const MAX: u64 = u64::MAX;
const ROW: [TermId; 5] = [UNBOUND; 5];
const X: Slot = Var(0);
const Y: Slot = Var(1);
const P: Slot = Const(Some(TermId(4)));
const Q: Slot = Const(Some(TermId(5)));
const A: Slot = Const(Some(TermId(1)));
const B: Slot = Const(Some(TermId(MAX)));

fn plan<S: Snapshot>(snap: &S) -> Bgp<'_, S> {
    Bgp {
        snap,
        w: ROW.len(),
        budget: None,
        ranges: None,
        interrupt: None,
        sorted_probe: false,
    }
}

fn evaluate<S: Snapshot>(
    bgp: &Bgp<'_, S>,
    pats: &[Pattern],
    limit: usize,
) -> (Result<(), Stop>, usize, usize) {
    let uses = Uses::compile(pats).unwrap();
    let axes = Pivots::choose(&uses, pats, &ROW).unwrap();
    let mut work = Work {
        limit,
        ..Work::default()
    };
    let mut trials = 0;
    let value = bgp.mandatory_witness(pats, &ROW, &uses, &axes, &mut work, &mut trials);
    (value, work.seeks, trials)
}

/// The independent oracle enumerates complete mappings to the two-key
/// domain, including all private variables. It never seeks an index.
fn present(graph: &[[u64; 3]], pats: &[Pattern]) -> bool {
    (0..(1 << ROW.len())).any(|assignment: usize| {
        pats.iter().all(|p| {
            graph.contains(&p.map(|slot| match slot {
                Var(v) => {
                    if assignment & (1 << v) == 0 {
                        1
                    } else {
                        MAX
                    }
                }
                Const(Some(id)) => id.0,
                Const(None) => unreachable!(),
            }))
        })
    })
}

#[test]
fn two_key_relations_cover_inverse_edges_ground_atoms_and_private_leaves() {
    let patterns: &[&[Pattern]] = &[
        &[[X, P, Y], [X, Q, A], [Y, Q, B]],
        &[[X, P, Y], [X, Q, Y]],
        &[[Y, Q, X], [X, P, Y], [X, P, Y]],
        &[[Y, Q, X], [X, Q, A], [X, P, Y], [B, P, Y]],
        &[[X, P, A], [A, Q, X]],
        &[[X, P, Var(2)], [X, Q, Var(3)], [Y, P, A], [B, Q, Y]],
        &[[X, P, Y], [X, Q, A], [Y, Q, B], [Var(2), P, Var(3)]],
        &[[A, Q, B], [X, P, Var(2)], [Var(3), Q, X]],
        &[[X, P, A], [X, P, A], [Y, Q, Var(2)]],
    ];
    let keys = [1, MAX];
    for mask in 0..256 {
        let graph: Vec<_> = (0..8)
            .filter(|i| mask & (1 << i) != 0)
            .map(|i| [keys[(i / 2) % 2], 4 + (i / 4) as u64, keys[i % 2]])
            .collect();
        let snap = Triples::new(&graph);
        let bgp = plan(&snap);
        for &template in patterns {
            let mut pats = template.to_vec();
            let exists = present(&graph, template);
            for _ in 0..pats.len() {
                let (answer, price, _) = evaluate(&bgp, &pats, LIMIT);
                assert_eq!(
                    answer,
                    if exists { Ok(()) } else { Err(Stop::Empty) },
                    "{mask} {pats:?}"
                );
                assert!(price > 0 && price <= LIMIT);
                let (early, debit, _) = evaluate(&bgp, &pats, price - 1);
                assert_eq!(early, Err(Stop::Budget));
                assert_eq!(debit, price - 1);
                assert_eq!(evaluate(&bgp, &pats, price).0, answer);
                pats.rotate_left(1);
            }
        }
    }
}

#[test]
fn matching_both_projections_does_not_establish_an_edge() {
    let graph = [[1, 4, MAX], [MAX, 4, 1], [MAX, 5, 1], [MAX, 5, MAX]];
    let snap = Triples::new(&graph);
    let bgp = plan(&snap);
    let pats = [[X, P, Y], [X, Q, A], [Y, Q, B]];
    let (answer, _, pairs) = evaluate(&bgp, &pats, LIMIT);
    assert_eq!((answer, pairs), (Err(Stop::Empty), 1));
    let mut positive = graph.to_vec();
    positive.push([MAX, 4, MAX]);
    let matched = Triples::new(&positive);
    assert_eq!(evaluate(&plan(&matched), &pats, LIMIT).0, Ok(()));
}

#[test]
fn declines_unsupported_shapes_and_bound_seeds_without_opening_a_cursor() {
    let graph = Triples::new(&[]);
    let bgp = plan(&graph);
    for pats in [
        vec![[X, P, Y], [Y, Q, Var(2)], [Var(2), P, X]],
        vec![[X, P, X], [X, Q, B]],
        vec![[X, P, Y], [X, Var(1), B]],
        vec![[X, P, A], [Y, Q, B]],
        vec![[X, P, A], [X, Q, Const(None)]],
        vec![[X, P, A]; 17],
    ] {
        assert!(!bgp.mandatory_empty(&pats, &ROW, false));
    }
    let pats = [[X, P, Y], [X, Q, A]];
    let mut seed = ROW;
    seed[4] = TermId(MAX);
    assert!(!bgp.mandatory_empty(&pats, &seed, false));
    assert!(!bgp.mandatory_empty(&pats, &ROW[..3], false));
    assert!(bgp.mandatory_empty(&pats, &ROW, false));
    assert!(bgp.mandatory_empty(&[[X, P, A]; 16], &ROW, false));
}
