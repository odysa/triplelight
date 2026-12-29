//! Visit each non-fork typed wedge once. The two diagonals own disjoint
//! contributions after the directed-cycle correction on the second.
use super::{Plan, Result, Ring, ensure};

#[derive(Clone, Copy, Default)]
struct List {
    begin: usize,
    mid: usize,
    end: usize,
}
#[derive(Clone, Copy, Default)]
struct Leg {
    to: usize,
    weight: u64,
}
struct Adjacency {
    heads: Vec<[List; 2]>,
    next: Vec<Leg>,
}
impl Adjacency {
    fn new(g: &Ring, plan: &Plan) -> Self {
        let mut heads = vec![[List::default(); 2]; g.ids.len()];
        let mut offset = 0;
        for (v, d) in g.degrees.iter().enumerate() {
            for s in 0..2 {
                heads[v][s] = List {
                    begin: offset,
                    mid: offset,
                    end: offset + d[s],
                };
                offset += d[s];
            }
        }
        let mut next = vec![Leg::default(); offset];
        // Grow the incoming prefix forward and outgoing suffix backward.
        // Reuse the end field as a cursor until the two meet.
        for (&e, &cw) in g.edges.iter().zip(&plan.cw) {
            for (u, v, s, inward) in [(e.a, e.b, 1, !cw), (e.b, e.a, 0, cw)] {
                let list = &mut heads[u][s];
                let at = if inward {
                    list.mid += 1;
                    list.mid - 1
                } else {
                    list.end -= 1;
                    list.end
                };
                next[at] = Leg { to: v, weight: e.w };
            }
        }
        for (lists, degrees) in heads.iter_mut().zip(&g.degrees) {
            for (list, &degree) in lists.iter_mut().zip(degrees) {
                debug_assert_eq!(list.mid, list.end);
                list.end = list.begin + degree;
            }
        }
        Self { heads, next }
    }

    fn branch(
        &self,
        root: usize,
        side: usize,
        mut see: impl FnMut(usize, usize, usize, u128) -> Result<()>,
    ) -> Result<u128> {
        let mut seen = 0;
        let first = self.heads[root][side];
        for i in first.begin..first.end {
            let a = self.next[i];
            let second = self.heads[a.to][side];
            let inward = i < first.mid;
            let stop = if inward { second.mid } else { second.end };
            seen += (stop - second.begin) as u128;
            for j in second.begin..stop {
                let b = self.next[j];
                // 0 sink, 1 directed away from root, 2 toward root.
                let kind = if inward {
                    2
                } else {
                    usize::from(j >= second.mid)
                };
                see(a.to, b.to, kind, a.weight as u128 * b.weight as u128)?;
            }
        }
        Ok(seen)
    }
}
#[derive(Default, Clone, Copy)]
struct Bin {
    stamp: usize,
    sum: [u128; 3],
    first: usize,
}
struct Half {
    mid: usize,
    kind: usize,
    next: usize,
}

#[derive(Default, Debug)]
pub struct Work {
    pub answer: u128,
    pub seen: u128,
    pub correction: u128,
    /// Peak live buffer capacity of adjacency, scratch and expansion halves.
    /// Excludes the input, plan, allocator overhead and callback-owned data.
    pub tracked_bytes: usize,
    pub emitted_terms: u128,
}

fn accept(correct: bool, a: usize, b: usize) -> bool {
    !correct || a == 0 || b == 0 || a == b
}

impl Ring {
    pub fn count(&self, plan: &Plan) -> Result<Work> {
        self.run(plan, None)
    }
    pub fn each(&self, plan: &Plan, mut emit: impl FnMut([u64; 4]) -> Result<()>) -> Result<Work> {
        self.run(plan, Some(&mut emit))
    }
    fn run(
        &self,
        plan: &Plan,
        mut emit: Option<&mut dyn FnMut([u64; 4]) -> Result<()>>,
    ) -> Result<Work> {
        ensure(
            plan.cw.len() == self.edges.len(),
            "wrong orientation length",
        )?;
        let graph = Adjacency::new(self, plan);
        let mut w = Work::default();
        let shared = graph.heads.capacity() * size_of::<[List; 2]>()
            + graph.next.capacity() * size_of::<Leg>();
        let mut halves = Vec::<Half>::new();
        for diag in 0..2 {
            let root = if self.parts[diag].len() >= self.parts[diag + 2].len() {
                diag
            } else {
                diag + 2
            };
            let opposite = self.parts[(root + 2) % 4].clone();
            let correct = diag == 1;
            let mut scratch = vec![Bin::default(); opposite.len()];
            for u in self.parts[root].clone() {
                halves.clear();
                w.seen += graph.branch(u, 1, |mid, v, kind, mass| {
                    let b = &mut scratch[v - opposite.start];
                    if b.stamp != u + 1 {
                        *b = Bin {
                            stamp: u + 1,
                            sum: [0; 3],
                            first: 0,
                        }
                    }
                    b.sum[kind] += mass;
                    if emit.is_some() {
                        halves.push(Half {
                            mid,
                            kind,
                            next: b.first,
                        });
                        b.first = halves.len();
                    }
                    Ok(())
                })?;
                w.seen += graph.branch(u, 0, |mid, v, kind, mass| {
                    let b = &scratch[v - opposite.start];
                    if b.stamp != u + 1 {
                        return Ok(());
                    }
                    let [sink, out, inward] = b.sum;
                    let included = sink
                        + if correct && kind == 2 { 0 } else { out }
                        + if correct && kind == 1 { 0 } else { inward };
                    w.answer += mass * included;
                    w.correction += mass * (sink + out + inward - included);
                    if let Some(cb) = emit.as_mut() {
                        let mut at = b.first;
                        while at != 0 {
                            let p = &halves[at - 1];
                            if accept(correct, p.kind, kind) {
                                let mut row =
                                    [self.ids[u], self.ids[p.mid], self.ids[v], self.ids[mid]];
                                row.rotate_right(root);
                                cb(row)?;
                                w.emitted_terms += 1;
                            }
                            at = p.next;
                        }
                    }
                    Ok(())
                })?;
            }
            let live = shared
                + scratch.capacity() * size_of::<Bin>()
                + halves.capacity() * size_of::<Half>();
            w.tracked_bytes = w.tracked_bytes.max(live);
        }
        ensure(w.seen == plan.cost, "work differs from orientation score")?;
        Ok(w)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::contract::Cell;

    #[test]
    fn skewed_support_reuses_cursors_and_accounts_for_expansion() {
        // Opposite scratch has one entry on each diagonal. A separate
        // pair of outgoing cursors per vertex would exceed that capacity.
        let g = Ring::new(&[
            vec![Cell(0, 0, 1)],
            (0..4).map(|i| Cell(0, i, 1)).collect(),
            (0..4).map(|i| Cell(i, i, 1)).collect(),
            (0..4).map(|i| Cell(i, 0, 1)).collect(),
        ]);
        assert_eq!(g.size(), (10, 13));
        let mut plan = g.plan("even").unwrap();
        let count = g.count(&plan).unwrap();
        let expected = 10 * size_of::<[List; 2]>() + 26 * size_of::<Leg>() + size_of::<Bin>();
        assert_eq!(count.tracked_bytes, expected);
        assert_eq!(count.answer, 4);
        let mut labels = Vec::new();
        let expanded = g
            .each(&plan, |row| {
                labels.push(row);
                Ok(())
            })
            .unwrap();
        labels.sort_unstable();
        assert_eq!(labels, (0..4).map(|i| [0, 0, i, i]).collect::<Vec<_>>());
        assert_eq!(expanded.answer, count.answer);
        assert!(expanded.tracked_bytes > count.tracked_bytes);
        plan.cw.pop();
        assert!(g.count(&plan).is_err());
    }
}
