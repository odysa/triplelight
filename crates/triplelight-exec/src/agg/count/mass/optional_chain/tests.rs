mod faults;
mod typed;

use super::*;
use crate::bgp::sorted_probe_tests::Triples;

const K: u64 = 10;
const P: u64 = 11;
const Q: u64 = 12;

fn binary(p: u64, reverse: bool, group: u8) -> Spoke {
    let slots = [Slot::Var(0), Slot::Const(Some(TermId(p))), Slot::Var(1)];
    Spoke::new(slots, usize::from(reverse), group)
}

fn example<'a, S: Snapshot + ?Sized>(
    graph: &'a S,
    mandatory: &'a [Spoke],
    private: &'a [Spoke],
    inverse: bool,
) -> Chain<'a, S> {
    let star = Star {
        graph,
        mandatory,
        optional: private,
    };
    Chain {
        star,
        link: binary(P, false, 0),
        tail: binary(Q, inverse, 0),
    }
}

fn compare(chain: &Chain<'_, impl Snapshot>, expected: u64) -> [Metrics; 3] {
    let mut common = None;
    let [f, r, race] = [Plan::Root, Plan::Reverse, Plan::Race].map(|direction| {
        let mut work = Work::default();
        let mut m = Metrics::default();
        let result = direction.count(chain, false, &mut work, &mut m, &|| {});
        assert_eq!(result.exact(), expected, "{direction:?}");
        let h = work.probes() - m.forward - m.reverse;
        let state = (h, work.live, m.edges, m.tail, m.missing);
        assert_eq!(*common.get_or_insert(state), state);
        assert!(m.qualifying <= m.parents && m.heavy <= m.owners);
        m
    });
    assert_eq!(f.forward, if f.tail > 1 { 2 * f.edges } else { 0 });
    assert_eq!((f.reverse, r.forward), (0, 0));
    let cheaper = f.forward.min(r.reverse);
    assert_eq!(race.reverse, cheaper);
    assert!(race.reverse + race.forward <= 2 * cheaper);
    if f.forward > 0 && r.reverse <= f.forward {
        assert!(race.finished && race.forward < r.reverse);
    } else {
        assert!(!race.finished);
        assert_eq!(race.forward, f.forward);
    }
    [f, r, race]
}

/// Explicitly bind the private witnesses. The last two OPTIONALs
/// use an unbound wildcard whenever a root cannot supply a child.
fn expand(graph: &[[u64; 3]], inverse: bool) -> u64 {
    let mut rows = 0;
    for &[x, _, _] in graph.iter().filter(|t| t[1] == K) {
        let padded = |p| {
            let mut matches = graph
                .iter()
                .filter(|t| t[0] == x && t[1] == p)
                .map(|t| Some(t[2]))
                .collect::<Vec<_>>();
            if matches.is_empty() {
                matches.push(None);
            }
            matches
        };
        for _ in padded(P) {
            for _ in padded(Q) {
                for child in padded(P) {
                    let mut hit = false;
                    for &[s, p, o] in graph {
                        if p == Q && child.is_none_or(|y| y == if inverse { o } else { s }) {
                            hit = true;
                            rows += 1;
                        }
                    }
                    rows += u64::from(!hit);
                }
            }
        }
    }
    rows
}

#[test]
fn every_pair_relation_both_orientations_and_shared_predicates() {
    let mut universe = Vec::new();
    for p in [K, P, Q] {
        for s in [1, u64::MAX] {
            for o in [1, u64::MAX] {
                universe.push([s, p, o]);
            }
        }
    }
    let base = [binary(K, false, 0)];
    let private = [binary(P, false, 1), binary(Q, false, 2)];
    for mask in 0usize..1 << universe.len() {
        let graph = universe
            .iter()
            .enumerate()
            .filter_map(|(i, t)| (mask & (1 << i) != 0).then_some(*t))
            .collect::<Vec<_>>();
        let snap = Triples::new(&graph);
        for inverse in [false, true] {
            compare(
                &example(&snap, &base, &private, inverse),
                expand(&graph, inverse),
            );
        }
    }
}

#[test]
fn unbound_global_matches_need_no_inverse_owner_lookup() {
    let mut graph = vec![[1, K, 1], [1, K, 2], [2, P, 9]];
    graph.extend((1..=1024).map(|z| [9, Q, z]));
    let snap = Triples::new(&graph);
    let base = [binary(K, false, 0)];
    for inverse in [false, true] {
        let metrics = compare(&example(&snap, &base, &[], inverse), 2048);
        for m in metrics {
            assert_eq!((m.missing, m.edges, m.owners, m.reverse), (1, 0, 0, 0));
        }
    }
}

#[test]
fn shared_heavy_endpoint_rechecks_even_the_rejected_parents() {
    let mut graph = vec![];
    graph.extend((1..=64).map(|x| [x, K, 1]));
    graph.extend((1..=128).map(|x| [x, P, 7]));
    graph.extend((1..=32).map(|z| [7, Q, z]));
    let snap = Triples::new(&graph);
    let base = [binary(K, false, 0)];
    let [f, r, race] = compare(&example(&snap, &base, &[], false), 64 * 32);
    assert_eq!(
        (r.owners, r.heavy, r.parents, r.qualifying),
        (1, 1, 128, 64)
    );
    assert_eq!(r.reverse, 2 + 2 * 128 + 1);
    assert_eq!(f.forward, 128);
    assert_eq!(race.reverse + race.forward, 2 * f.forward);
}

#[test]
fn no_repeated_owner_can_make_either_direction_expensive() {
    let base = [binary(K, false, 0)];
    for (p, q) in [(512, 2), (1, 512), (511, 511)] {
        let mut graph = vec![[1, K, 1]];
        graph.extend((1..=p).map(|y| [1, P, y]));
        graph.extend((1..=q).map(|y| [y, Q, 1]));
        let snap = Triples::new(&graph);
        let [f, r, race] = compare(&example(&snap, &base, &[], false), p);
        assert_eq!(r.heavy, 0);
        assert_eq!(f.forward, 2 * u128::from(p));
        assert_eq!(r.reverse, 2 * u128::from(q));
        assert_eq!(race.finished, q <= p);
        assert_eq!(race.forward, if q <= p { 0 } else { f.forward });
    }
}

#[test]
fn a_late_reverse_win_discards_the_first_nonzero_correction() {
    let snap = Triples::new(&[
        [1, K, 1],
        [2, K, 1],
        [1, P, 3],
        [1, P, 4],
        [2, P, 5],
        [3, Q, 1],
        [3, Q, 2],
    ]);
    let base = [binary(K, false, 0)];
    let [f, r, race] = compare(&example(&snap, &base, &[], false), 4);
    assert_eq!((f.forward, r.reverse), (6, 5));
    assert_eq!((race.forward, race.reverse), (4, 5));
    assert_eq!(race.forward + race.reverse, 2 * r.reverse - 1);
}

#[test]
fn an_oversized_prefix_can_still_be_annulled_before_the_final_mass() {
    let mut graph: Vec<_> = (1..=32).map(|o| [1, K, o]).collect();
    graph.extend((1..=40).map(|o| [2, 20, o]));
    graph.extend([[1, P, 2], [2, Q, 3], [2, Q, 4]]);
    let snap = Triples::new(&graph);
    let mut base = [binary(K, false, 0); 14];
    base[13] = binary(20, false, 0);
    compare(&example(&snap, &base, &[], false), 0);
    let chain = example(&snap, &base[..13], &[], false);
    for plan in [Plan::Root, Plan::Reverse, Plan::Race] {
        let mass = plan.count(
            &chain,
            false,
            &mut Work::default(),
            &mut Metrics::default(),
            &|| {},
        );
        assert!(!mass.fits());
        assert!(std::panic::catch_unwind(|| mass.exact()).is_err());
    }
}
