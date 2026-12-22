//! Weighted bipartite independent set on consecutive axial bonds.
//! Endpoint conflicts suffice for storage. For two axes geometric
//! crossing conflicts additionally guarantee a common execution order.

#[path = "../../../rect/flow.rs"]
mod flow;
use super::super::word::low;
use super::{saving, Bond, Construction};
use flow::Network;

fn intersects(raw: &[u64], a: Bond, b: Bond) -> bool {
    let [l, r] = [raw[a.first], raw[a.last]];
    let [u, v] = [raw[b.first], raw[b.last]];
    (0..3).all(|d| low(l, d) <= low(v, d) && low(u, d) <= low(r, d))
}

pub(super) fn pair(
    raw: &[u64],
    left: &[Bond],
    right: &[Bond],
    planar: bool,
    work: &mut Construction,
) -> Vec<Bond> {
    if left.is_empty() || right.is_empty() {
        return left.iter().chain(right).copied().collect();
    }
    let lw = saving(left[0].axis);
    let rw = saving(right[0].axis);
    let total = left.len() * lw + right.len() * rw;
    let mut graph = Network::new(left.len() + right.len(), total as u128);
    let a: Vec<_> = left.iter().map(|_| graph.source(lw as u128)).collect();
    let b: Vec<_> = right
        .iter()
        .map(|_| graph.destination(rw as u128))
        .collect();
    if planar {
        for (&x, &i) in left.iter().zip(&a) {
            for (&y, &j) in right.iter().zip(&b) {
                if intersects(raw, x, y) {
                    graph.link(i, j);
                }
            }
        }
        work.crossing_tests += (left.len() * right.len()) as u64;
    } else {
        let mut touching = vec![None; raw.len()];
        for (&y, &j) in right.iter().zip(&b) {
            for slot in [y.first, y.last] {
                touching[slot] = Some(match touching[slot] {
                    Some(k) => graph.union(k, j),
                    None => j,
                });
            }
        }
        for (&x, &i) in left.iter().zip(&a) {
            for slot in [x.first, x.last] {
                if let Some(j) = touching[slot] {
                    graph.link(i, j);
                }
            }
        }
    }
    let cut = graph.cut();
    let mut chosen = Vec::with_capacity(raw.len());
    chosen.extend(
        left.iter()
            .zip(a)
            .filter_map(|(x, i)| cut.reachable[i].then_some(*x)),
    );
    chosen.extend(
        right
            .iter()
            .zip(b)
            .filter_map(|(y, j)| (!cut.reachable[j]).then_some(*y)),
    );
    assert_eq!(
        chosen.iter().map(|e| saving(e.axis)).sum::<usize>() + cut.value as usize,
        total
    );
    work.arcs += cut.arcs as u64;
    work.phases += cut.phases as u64;
    work.networks += 1;
    chosen
}
