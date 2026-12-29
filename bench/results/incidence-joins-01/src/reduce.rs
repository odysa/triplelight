//! Keep one variable as two lists. Plan before forming any label products.
use super::{Result, contract::Cell, ensure, incidence::Side, index::Image, invalid};
use std::{cmp::Ordering, collections::BTreeMap, ops::Range};

#[derive(Default, Debug)]
pub struct Stats {
    pub incidences: u64,
    pub active: [u64; 3],
    pub products: [u128; 3],
    pub kept: usize,
    pub volume: u64,
}

#[derive(Clone, Copy)]
struct Ends<'a>(&'a Side, &'a Side);
impl Ends<'_> {
    fn shared(&self, mut visit: impl FnMut(u64, Range<usize>, Range<usize>)) {
        let (l, r) = (self.0, self.1);
        let (mut i, mut j) = (0, 0);
        while i < l.len() && j < r.len() {
            match l.key(i).cmp(&r.key(j)) {
                Ordering::Less => i = l.skip_to(i + 1, r.key(j)),
                Ordering::Greater => j = r.skip_to(j + 1, l.key(i)),
                Ordering::Equal => {
                    let x = l.next_key(i);
                    let y = r.next_key(j);
                    visit(l.key(i), i..x, j..y);
                    i = x;
                    j = y;
                }
            }
        }
    }
    fn budget(&self, axis: usize, stats: &mut Stats) {
        stats.incidences += (self.0.len() + self.1.len()) as u64;
        self.shared(|_, a, b| {
            stats.active[axis] += (a.len() + b.len()) as u64;
            stats.products[axis] += a.len() as u128 * b.len() as u128;
        });
    }
}

type Terms = BTreeMap<(u64, u64), Vec<u64>>;
#[derive(Default)]
pub struct Cycle {
    pub edges: [Vec<Cell>; 4],
    pub stats: Stats,
    witnesses: [Terms; 2],
}
impl Cycle {
    pub fn prepare(img: &Image, q: [u64; 3], pivot: Option<usize>, rows: bool) -> Result<Self> {
        ensure(pivot.is_none_or(|i| i < 3), "unknown pivot")?;
        let mut result = Cycle::default();
        let [Some(p), Some(q), Some(r)] = q.map(|id| img.lookup(id)) else {
            result.stats.kept = pivot.unwrap_or_default();
            return Ok(result);
        };
        let axes = [
            Ends(r.side(true), p.side(false)),
            Ends(p.side(true), q.side(false)),
            Ends(q.side(true), r.side(false)),
        ];
        let stats = &mut result.stats;
        for (i, a) in axes.iter().enumerate() {
            a.budget(i, stats)
        }
        let score = |i: usize| {
            stats.active[i] as u128 + stats.products[(i + 1) % 3] + stats.products[(i + 2) % 3]
        };
        let at = pivot.unwrap_or_else(|| (0..3).min_by_key(|&i| score(i)).unwrap());
        stats.kept = at;
        // An empty shared domain proves zero. No products will be formed,
        // even when the requested pivot would otherwise exceed the budget.
        if stats.active.contains(&0) {
            return Ok(result);
        }
        let volume = score(at);
        ensure(
            volume <= stats.incidences as u128,
            "pivot exceeds incidence budget",
        )?;
        img.limits.check(volume as usize)?;
        stats.volume = volume as u64;
        let axis = axes[at];
        axis.shared(|term, left, right| {
            for i in left {
                result.edges[3].push(Cell(axis.0.label(i), term, 1))
            }
            for i in right {
                result.edges[0].push(Cell(term, axis.1.label(i), 1))
            }
        });
        for j in 0..2 {
            let index = (at + j + 1) % 3;
            let axis = axes[index];
            let mut pairs = Vec::with_capacity(stats.products[index] as usize);
            axis.shared(|term, left, right| {
                for l in left {
                    for r in right.clone() {
                        let key = (axis.0.label(l), axis.1.label(r));
                        pairs.push(Cell(key.0, key.1, 1));
                        if rows {
                            result.witnesses[j].entry(key).or_default().push(term)
                        }
                    }
                }
            });
            pairs.sort_unstable();
            pairs.dedup_by(|x, y| {
                if x.0 == y.0 && x.1 == y.1 {
                    y.2 += x.2;
                    true
                } else {
                    false
                }
            });
            result.edges[j + 1] = pairs;
        }
        Ok(result)
    }
    pub fn expand(
        &self,
        [t, p, q, r]: [u64; 4],
        mut emit: impl FnMut([u64; 3]) -> Result<()>,
    ) -> Result<()> {
        let a = self.stats.kept;
        let mut row = [0; 3];
        row[a] = t;
        let yy = self.witnesses[0]
            .get(&(p, q))
            .ok_or_else(|| invalid("no left witnesses"))?;
        let zz = self.witnesses[1]
            .get(&(q, r))
            .ok_or_else(|| invalid("no right witnesses"))?;
        for &y in yy {
            row[(a + 1) % 3] = y;
            for &z in zz {
                row[(a + 2) % 3] = z;
                emit(row)?
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::index::Facts;

    #[test]
    fn empty_domains_skip_pivot_cost_but_nonempty_ones_still_pay() {
        let mut facts = Facts::from([
            (1, (0..5).map(|i| (i, 31)).collect()),
            (2, (0..5).map(|i| (31, 100 + i)).collect()),
            (3, vec![(78, 77)]),
        ]);
        let empty = Image::build(&facts, "pick-030").unwrap();
        for pivot in [None, Some(0), Some(1), Some(2)] {
            let cycle = Cycle::prepare(&empty, [1, 2, 3], pivot, true).unwrap();
            assert_eq!(cycle.stats.incidences, 22);
            assert_eq!(cycle.stats.products, [0, 25, 0]);
            assert_eq!(cycle.stats.volume, 0);
            assert!(cycle.edges.iter().all(Vec::is_empty));
            assert!(cycle.witnesses.iter().all(Terms::is_empty));
            if let Some(i) = pivot {
                assert_eq!(cycle.stats.kept, i);
            }
        }
        assert!(Cycle::prepare(&empty, [1, 2, 3], Some(3), false).is_err());
        let missing = Cycle::prepare(&empty, [1, 2, 9], Some(2), false).unwrap();
        assert_eq!((missing.stats.kept, missing.stats.volume), (2, 0));

        facts.insert(3, vec![(100, 0)]);
        let present = Image::build(&facts, "pick-030").unwrap();
        assert!(Cycle::prepare(&present, [1, 2, 3], Some(0), false).is_err());
        let safe = Cycle::prepare(&present, [1, 2, 3], None, false).unwrap();
        assert_eq!((safe.stats.kept, safe.stats.volume), (1, 12));
    }
}
