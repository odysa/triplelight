//! A bound ?x :p+ ?x needs a nonempty closed walk. Each row key has
//! only one demand. Keep two temporary BFS queues and move *proofs*
//! between roots instead of retaining either queue across roots.
use super::{Counts, Meter, Record, Space, Table, TermId, UNBOUND, index::END};
use crate::{
    model::Perm,
    storage::{Probe, Snapshot},
    storage_failure,
};
use std::sync::OnceLock;

#[derive(Clone, Copy)]
pub(super) enum Sharing {
    None,
    Walk,
    Cut,
    Both,
    Prune,
}

pub(super) fn policy() -> Option<Sharing> {
    static CHOICE: OnceLock<Option<Sharing>> = OnceLock::new();
    *CHOICE.get_or_init(|| match std::env::var("TL_CRJ_DIAGONAL").as_deref() {
        Ok("base") => Some(Sharing::None),
        Ok("walk") => Some(Sharing::Walk),
        Ok("cut") => Some(Sharing::Cut),
        Ok("both") => Some(Sharing::Both),
        Ok("prune") => Some(Sharing::Prune),
        _ => None,
    })
}

struct Demand {
    key: TermId,
    answer: Option<bool>,
}

impl Record for Demand {
    type Key = TermId;
    fn key(&self) -> TermId {
        self.key
    }
}

/// Ordinals are discovery order. A predecessor suffices to reconstruct
/// the witness. For backward edges ending here save only the furthest
/// source, plus one so that zero means there was no such edge.
struct Visit {
    key: TermId,
    parent: u32,
    through: u32,
}

impl Record for Visit {
    type Key = TermId;
    fn key(&self) -> TermId {
        self.key
    }
}

struct Sweep<'a> {
    probe: Box<dyn Probe + 'a>,
    order: Table<Visit>,
    cursor: u32,
    last: TermId,
}

impl<'a> Sweep<'a> {
    fn new(probe: Box<dyn Probe + 'a>) -> Self {
        Self {
            probe,
            order: Table::new(),
            cursor: 0,
            last: UNBOUND,
        }
    }

    fn start(&mut self, key: TermId, space: &mut Space<'_>) -> Option<()> {
        self.order.clear(space);
        self.order.intern(
            Visit {
                key,
                parent: END,
                through: 0,
            },
            space,
        )?;
        self.cursor = 0;
        self.last = UNBOUND;
        Some(())
    }

    fn done(&self) -> bool {
        self.cursor as usize == self.order.len()
    }

    fn step(
        &mut self,
        p: TermId,
        blocked: Option<&Table<Demand>>,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<u32>> {
        let source = self.order.get(self.cursor).key;
        let value = self.last.0.checked_add(1).and_then(|from| {
            meter
                .probe(true, || self.probe.seek(&[p, source], TermId(from)))
                .unwrap_or_else(|e| storage_failure(e))
        });
        meter.return_event(value.is_some(), space);
        if let Some(key) = value {
            self.last = key;
            // Every vertex on a closed walk admits its own nonempty
            // return. An earlier negative can be removed, even when
            // the proof itself used older negatives. Still pay the edge.
            if let Some(known) = blocked
                && let Some(id) = known.find(key)
                && known.get(id).answer == Some(false)
            {
                meter.pruned();
                return Some(None);
            }
            let (i, _) = self.order.intern(
                Visit {
                    key,
                    parent: self.cursor,
                    through: 0,
                },
                space,
            )?;
            if i <= self.cursor {
                // The queue consumes source ordinals in increasing order.
                self.order.edit(i).through = self.cursor + 1;
            }
            Some(Some(i))
        } else {
            self.last = UNBOUND;
            self.cursor += 1;
            Some(None)
        }
    }

    // Map a fresh ordinal to both proof chains without looking up the
    // originating vertex again or exposing the visited directory.
    fn meeting(&self, arrival: u32, other: &Self) -> Option<(u32, u32)> {
        let key = self.order.get(arrival).key;
        // A direct return to the seed uses its incoming edge, not
        // the seed's empty predecessor chain.
        let witness = if arrival == 0 { self.cursor } else { arrival };
        Some((witness, other.order.find(key)?))
    }

    fn witness(&self, mut i: u32, demands: &mut Table<Demand>, space: &Space<'_>) {
        let mut steps = 0usize;
        while i != END {
            if steps.is_multiple_of(4096) {
                space.check()
            }
            steps += 1;
            let visit = self.order.get(i);
            if let Some(j) = demands.find(visit.key) {
                debug_assert_ne!(demands.get(j).answer, Some(false));
                demands.edit(j).answer = Some(true);
            }
            i = visit.parent;
        }
    }

    // Only a completely exhausted sweep is closed under outgoing edges.
    // A cycle through rank i has a backward edge spanning i. For a
    // self-loop the interval contains just i. Gaps are negative proofs.
    fn gaps(&self, demands: &mut Table<Demand>, space: &Space<'_>) {
        debug_assert!(self.done());
        let mut limit = 0;
        for i in 0..self.cursor {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let visit = self.order.get(i);
            limit = limit.max(visit.through);
            if i >= limit
                && let Some(j) = demands.find(visit.key)
            {
                debug_assert_ne!(demands.get(j).answer, Some(true));
                demands.edit(j).answer = Some(false);
            }
        }
    }
}

/// Keep the same two-event rounds as the paired meeting rule. A newly
/// seen vertex equal to the other seed is a direct nonempty return.
/// Two seeds alone must never settle a plus query.
fn search(
    sides: &mut [Sweep<'_>; 2],
    p: TermId,
    root: TermId,
    sharing: Sharing,
    demands: &mut Table<Demand>,
    meter: &mut Meter,
    space: &mut Space<'_>,
) -> Option<bool> {
    let [out, back] = sides;
    out.start(root, space)?;
    back.start(root, space)?;
    loop {
        meter.round(space);
        let blocked = matches!(sharing, Sharing::Prune).then_some(&*demands);
        let x = out.step(p, blocked, meter, space)?;
        let y = back.step(p, blocked, meter, space)?;
        let meet = x
            .and_then(|i| out.meeting(i, back))
            .or_else(|| y.and_then(|j| back.meeting(j, out)).map(|(j, i)| (i, j)));
        if let Some((i, j)) = meet {
            if matches!(sharing, Sharing::Walk | Sharing::Both | Sharing::Prune) {
                out.witness(i, demands, space);
                back.witness(j, demands, space);
            }
            return Some(true);
        }
        if out.done() || back.done() {
            if matches!(sharing, Sharing::Cut | Sharing::Both | Sharing::Prune) {
                if out.done() {
                    out.gaps(demands, space)
                }
                if back.done() {
                    back.gaps(demands, space)
                }
            }
            return Some(false);
        }
    }
}

pub(super) fn retain<G: Snapshot + ?Sized>(
    graph: &G,
    predicate: TermId,
    input: (&mut Vec<super::Row>, usize),
    sharing: Sharing,
    meter: &mut Meter,
    space: &mut Space<'_>,
) -> Option<Counts> {
    let (rows, slot) = input;
    let mut demands = Table::new();
    for (i, row) in rows.iter().enumerate() {
        if i.is_multiple_of(4096) {
            space.check()
        }
        demands.intern(
            Demand {
                key: row[slot],
                answer: None,
            },
            space,
        )?;
    }
    // Inversion reverses every closed walk, preserving its start vertex.
    let mut sweeps = [
        Sweep::new(graph.probe(Perm::Pso)),
        Sweep::new(graph.probe(Perm::Pos)),
    ];
    let n = demands.len();
    for i in 0..n as u32 {
        if i.is_multiple_of(4096) {
            space.check()
        }
        if let Some(answer) = demands.get(i).answer {
            meter.return_reuse(answer);
            continue;
        }
        let key = demands.get(i).key;
        let answer = search(
            &mut sweeps,
            predicate,
            key,
            sharing,
            &mut demands,
            meter,
            space,
        )?;
        demands.edit(i).answer = Some(answer);
    }
    let mut i = 0usize;
    rows.retain(|r| {
        if i.is_multiple_of(4096) {
            space.check()
        }
        i += 1;
        let index = demands.find(r[slot]).unwrap();
        demands.get(index).answer.unwrap()
    });
    space.check();
    Some(Counts {
        sources: n,
        targets: n,
        pairs: n,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{MemoryBudget, bgp::sorted_probe_tests::Triples};

    fn run(edges: &[[u64; 3]], order: &[u64], sharing: Sharing) -> (Vec<Vec<TermId>>, u64) {
        let g = Triples::new(edges);
        let mut rows: Vec<_> = order
            .iter()
            .enumerate()
            .map(|(i, &s)| vec![TermId(s), TermId(i as u64 + 1)])
            .collect();
        let mut meter = Meter::default();
        let mut space = Space::new(None, 0, None).unwrap();
        retain(
            &g,
            TermId(8),
            (&mut rows, 0),
            sharing,
            &mut meter,
            &mut space,
        )
        .unwrap();
        let (events, rounds, _, _) = meter.work();
        assert_eq!(events, rounds * 2);
        (rows, events)
    }

    #[test]
    fn compare_with_boolean_matrix_closure_across_orders_and_repeated_keys() {
        for bits in 0..512 {
            let mut edges = Vec::new();
            let mut reach = [[false; 3]; 3];
            for (i, row) in reach.iter_mut().enumerate() {
                for (j, entry) in row.iter_mut().enumerate() {
                    if bits & (1 << (3 * i + j)) != 0 {
                        *entry = true;
                        edges.push([1 + i as u64, 8, 1 + j as u64]);
                    }
                }
            }
            for k in 0..3 {
                for i in 0..3 {
                    for j in 0..3 {
                        reach[i][j] |= reach[i][k] && reach[k][j];
                    }
                }
            }
            for [a, b, c] in [
                [1, 2, 3],
                [1, 3, 2],
                [2, 1, 3],
                [2, 3, 1],
                [3, 1, 2],
                [3, 2, 1],
            ] {
                let input = [a, b, a, c, b, 9];
                let expected: Vec<_> = input
                    .iter()
                    .enumerate()
                    .filter_map(|(i, &v)| {
                        let j = (v - 1) as usize;
                        (j < 3 && reach[j][j]).then(|| vec![TermId(v), TermId(i as u64 + 1)])
                    })
                    .collect();
                let (rows, baseline) = run(&edges, &input, Sharing::None);
                assert_eq!(rows, expected);
                for choice in [Sharing::Cut, Sharing::Walk, Sharing::Both, Sharing::Prune] {
                    let (rows, work) = run(&edges, &input, choice);
                    assert_eq!(rows, expected, "graph {bits}, order {input:?}");
                    assert!(work <= baseline);
                }
            }
        }
    }

    #[test]
    fn a_witness_pays_the_entire_ring_and_closed_gaps_pay_the_line() {
        let ring: Vec<_> = (1..=64).map(|i| [i, 8, i % 64 + 1]).collect();
        let input: Vec<_> = (1..=64).collect();
        assert_eq!(run(&ring, &input, Sharing::None).1, 64 * 126);
        let (rows, work) = run(&ring, &input, Sharing::Both);
        assert_eq!((rows.len(), work), (64, 126));
        let mut middle: Vec<_> = (1..=63).collect();
        middle.swap(0, 31);
        let (rows, work) = run(&ring[..62], &middle, Sharing::Both);
        assert!(rows.is_empty());
        assert_eq!(work, 126);
        assert!(run(&ring[..62], &middle, Sharing::Walk).1 > work);
    }

    #[test]
    fn no_inference_from_a_partial_frontier_or_an_interval_cover() {
        // Only the reverse sweep from 1 finishes. In the other direction
        // a back edge at 4 will close the cycle. Vertex 5 is a dead end.
        let edges = [
            [1, 8, 2],
            [2, 8, 3],
            [3, 8, 4],
            [4, 8, 2],
            [2, 8, 5],
            [6, 8, 6],
        ];
        let (rows, _) = run(&edges, &[1, 2, 3, 4, 5, 6], Sharing::Both);
        let actual: Vec<_> = rows.iter().map(|r| r[0].0).collect();
        assert_eq!(actual, [2, 3, 4, 6]);
    }

    #[test]
    fn losing_capacity_mid_sweep_keeps_every_original_row() {
        let ring: Vec<_> = (1..=1024).map(|i| [i, 8, i % 1024 + 1]).collect();
        let graph = Triples::new(&ring);
        let mut rows = vec![vec![TermId(1)], vec![TermId(2)]];
        let original = rows.clone();
        let budget = MemoryBudget::new(2048);
        let mut space = Space::new(Some(&budget), 0, None).unwrap();
        let mut meter = Meter::default();
        assert!(
            retain(
                &graph,
                TermId(8),
                (&mut rows, 0),
                Sharing::Both,
                &mut meter,
                &mut space
            )
            .is_none()
        );
        assert!(meter.work().0 > 8);
        assert_eq!(rows, original);
        drop(space);
        assert!(budget.try_charge(2048).is_ok());
    }
    #[test]
    fn negative_barriers_bound_work_on_every_seven_node_line_order() {
        fn permute(a: &mut [u64], i: usize, line: &[[u64; 3]]) {
            if i == a.len() {
                let (rows, work) = run(line, a, Sharing::Prune);
                assert!(rows.is_empty());
                assert!(work <= 4 * a.len() as u64, "{a:?} took {work}");
                return;
            }
            for j in i..a.len() {
                a.swap(i, j);
                permute(a, i + 1, line);
                a.swap(i, j);
            }
        }
        let line: Vec<_> = (1..=6).map(|s| [s, 8, s + 1]).collect();
        permute(&mut [1, 2, 3, 4, 5, 6, 7], 0, &line);
        let large: Vec<_> = (1..=510).map(|s| [s, 8, s + 1]).collect();
        let keys: Vec<_> = (1..=511).collect();
        assert_eq!(run(&large, &keys, Sharing::Prune).1, 2040);
    }

    #[test]
    fn a_direct_return_keeps_the_nonempty_predecessor_chain() {
        let mut edges = vec![[1, 8, 2], [2, 8, 3], [3, 8, 1]];
        // A long incoming prefix delays the reverse meeting. The
        // forward side returns to the already visited seed first.
        edges.extend((10..30).map(|i| [i, 8, 31]));
        edges[0][0] = 31;
        edges[1][2] = 32;
        edges[2] = [32, 8, 31];
        let (rows, events) = run(&edges, &[31, 2, 32], Sharing::Prune);
        assert_eq!((rows.len(), events), (3, 10));
    }
}
