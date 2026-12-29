//! Project a pair of bags without constructing their joined rows.
//! Only arms of successful groups enter the dictionary. A lane is zero
//! for an absent binding and one plus its physical code otherwise.
//! A variable shared by the arms is fixed by the seed and agrees.

mod mask;
use super::{Columns, MAX_ROWS, Records, WIDTH};
use crate::model::id_tag;
use crate::{Ctx, Row, Snapshot, TermId, UNBOUND};

#[derive(Default)]
struct Groups {
    ranges: Vec<(usize, usize)>,
    packed: Vec<u64>,
}
impl Groups {
    fn reset(&mut self) {
        self.ranges.clear();
        self.packed.clear();
    }

    fn read(
        &mut self,
        (group, rows): (usize, &[Row]),
        keys: &[(usize, bool)],
        dict: &mut Columns,
        poll: &impl Fn(),
    ) -> Option<&[u64]> {
        if group >= MAX_ROWS || rows.is_empty() {
            return None;
        }
        if group >= self.ranges.len() {
            self.ranges
                .try_reserve(group + 1 - self.ranges.len())
                .ok()?;
            self.ranges.resize(group + 1, (0, 0));
        }
        if self.ranges[group].1 == 0 {
            self.packed.try_reserve(rows.len()).ok()?;
            let start = self.packed.len();
            let mut last = [UNBOUND; WIDTH];
            let mut bits = [0u16; WIDTH];
            for row in rows {
                if self.packed.len().is_multiple_of(1024) {
                    poll()
                }
                for (k, &(col, _)) in keys.iter().enumerate() {
                    let id = *row.get(col)?;
                    if id == last[k] {
                        continue;
                    }
                    last[k] = id;
                    if id == UNBOUND {
                        bits[k] = 0;
                    } else {
                        if id_tag::of(id) != id_tag::IRI {
                            return None;
                        }
                        bits[k] = dict.code(id)?.checked_add(1)?;
                    }
                }
                self.packed.push(combine(bits));
            }
            self.ranges[group] = (start, self.packed.len());
        }
        let (a, b) = self.ranges[group];
        Some(&self.packed[a..b])
    }
}
fn combine(a: [u16; 4]) -> u64 {
    u64::from(a[0]) | (u64::from(a[1]) << 16) | (u64::from(a[2]) << 32) | (u64::from(a[3]) << 48)
}

fn unpack(key: u64, n: usize) -> Option<[u16; 4]> {
    let mut out = [0; 4];
    for (k, b) in out.iter_mut().take(n).enumerate() {
        *b = ((key >> (16 * k)) as u16).checked_sub(1)?;
    }
    Some(out)
}

#[derive(Default)]
struct Builder {
    part: usize,
    a: Groups,
    b: Groups,
    keys: usize,
    entries: usize,
    result: Records,
}

impl Builder {
    fn hit(
        &mut self,
        partition: usize,
        a: (usize, &[Row]),
        b: (usize, &[Row]),
        keys: &[(usize, bool)],
        poll: &impl Fn(),
    ) -> Option<()> {
        if self.part != partition {
            self.part = partition;
            self.entries += self.a.packed.len() + self.b.packed.len();
            self.a.reset();
            self.b.reset();
        }
        let cols = &mut self.result.columns;
        let aa = self.a.read(a, keys, cols, poll)?;
        let bb = self.b.read(b, keys, cols, poll)?;
        let n = aa.len().checked_mul(bb.len())?;
        if self.result.rows.checked_add(n)? > MAX_ROWS {
            return None;
        }
        self.result.runs.try_reserve(n).ok()?;
        self.keys += 1;
        for &x in aa {
            for &y in bb {
                if self.result.rows.is_multiple_of(1024) {
                    poll()
                }
                let tuple = unpack(x | y, keys.len())?;
                self.result.push(tuple, 1);
            }
        }
        Some(())
    }

    fn finish(
        self,
        dict: &(impl crate::storage::Dictionary + ?Sized),
        keys: &[(usize, bool)],
        projection: &[usize],
        poll: &impl Fn(),
    ) -> Option<(usize, Vec<TermId>)> {
        let n = self.result.rows;
        if n < 2 {
            return None;
        }
        let ids = self.result.finish(dict, keys, projection, true, poll)?;
        if std::env::var("TL_ORDERED_PROJECT_TRACE").as_deref() == Ok("1") {
            let seen = self.entries + self.a.packed.len() + self.b.packed.len();
            eprintln!(
                "GROUP253 packed rows={n} matches={} encoded={seen}",
                self.keys
            );
        }
        Some((n, ids))
    }
}

#[derive(Default)]
struct MaskBuilder {
    part: Option<usize>,
    a: Groups,
    b: Groups,
    matches: mask::Matches,
    cols: Columns,
    rows: usize,
    cells: usize,
}

impl MaskBuilder {
    fn hit(
        &mut self,
        partition: usize,
        a: (usize, &[Row]),
        b: (usize, &[Row]),
        keys: &[(usize, bool)],
        poll: &impl Fn(),
    ) -> Option<()> {
        if *self.part.get_or_insert(partition) != partition {
            return None;
        }
        let len = a.1.len().checked_mul(b.1.len())?;
        self.rows = self.rows.checked_add(len)?;
        if self.rows > MAX_ROWS {
            return None;
        }
        self.a.read(a, keys, &mut self.cols, poll)?;
        self.b.read(b, keys, &mut self.cols, poll)?;
        self.matches.hit(a.0, b.0)?;
        self.cells += 1;
        Some(())
    }
    fn finish(
        self,
        dict: &(impl crate::storage::Dictionary + ?Sized),
        keys: &[(usize, bool)],
        projection: &[usize],
        poll: &impl Fn(),
    ) -> Option<(usize, Vec<TermId>)> {
        let n = self.rows;
        if n < 2 {
            return None;
        }
        let ranks = super::lexical_ranks(dict, self.cols.codes, true, poll)?;
        let (ids, inner, runs) = mask::Output {
            projection,
            keys,
            ranks: &ranks,
            ids: &self.cols.originals,
            rows: n,
        }
        .stream(&self.a, &self.b, self.matches, poll)?;
        if std::env::var("TL_ORDERED_PROJECT_TRACE").as_deref() == Ok("1") {
            let seen = self.a.packed.len() + self.b.packed.len();
            eprintln!(
                "GROUP253 mask rows={n} matches={} encoded={seen} inner={inner} runs={runs}",
                self.cells
            );
        }
        Some((n, ids))
    }
}

type Sink<'a> = dyn FnMut(usize, (usize, &[Row]), (usize, &[Row])) -> Option<()> + 'a;

// The caller supplies a single-use producer. The ranker knows only
// contiguous witness groups and cannot invoke a graph operator.
impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    pub(crate) fn ordered_groups(
        &self,
        keys: &[(usize, bool)],
        projection: &[usize],
        stream: bool,
        visit: impl FnOnce(&mut Sink<'_>) -> Option<()>,
    ) -> Option<(usize, Vec<TermId>)> {
        if !(1..=WIDTH).contains(&keys.len())
            || !(1..=WIDTH).contains(&projection.len())
            || projection.iter().any(|&j| j >= keys.len())
        {
            return None;
        }
        let poll = || self.check();
        if stream {
            let mut plan = MaskBuilder::default();
            visit(&mut |i, a, b| plan.hit(i, a, b, keys, &poll))?;
            return crate::phase::sort(|| plan.finish(self.snap, keys, projection, &poll));
        }
        let mut plan = Builder::default();
        visit(&mut |i, a, b| plan.hit(i, a, b, keys, &poll))?;
        crate::phase::sort(|| plan.finish(self.snap, keys, projection, &poll))
    }
}
#[cfg(test)]
mod mask_cases;

#[cfg(test)]
mod tests {
    use super::*;
    use crate::expr::order::order;
    use crate::expr::sort::iri_rank::tests::{Dict, id, node};

    #[test]
    fn arbitrary_ties_repeated_witnesses_and_empty_lanes() {
        let terms = ["urn:z", "urn:a", "urn:z", "urn:b", "urn:α", "urn:A"];
        let dict = Dict::new(terms.iter().map(|s| node(s)).collect());
        for width in 1..=4 {
            for desc in 0..(1u8 << width) {
                for flip in [true, false] {
                    let keys: Vec<_> = [2, 1, 0, 3]
                        .into_iter()
                        .take(width)
                        .enumerate()
                        .map(|(j, k)| (k, desc & (1 << j) != 0))
                        .collect();
                    let projection: Vec<_> = (0..width).rev().take(3).collect();
                    let mut plan = Builder::default();
                    let mut all = Vec::new();
                    for k in 1..=3 {
                        let seed = id(k);
                        let left = |i: usize| vec![vec![seed, id(i), UNBOUND, id(i % 3)]; i + 1];
                        let right =
                            |i: usize| vec![vec![seed, UNBOUND, id((i + k) % 6), UNBOUND]; 2];
                        for (i, j) in [(0, 5), (0, 1), (2, 5), (4, 2), (2, 5), (1, 2), (3, 0)] {
                            let u = left(i);
                            let v = right(j);
                            let mut a = (i, u.as_slice());
                            let mut b = (j, v.as_slice());
                            if flip {
                                std::mem::swap(&mut a, &mut b);
                            }
                            plan.hit(k, a, b, &keys, &|| {}).unwrap();
                            for row in a.1 {
                                for value in b.1 {
                                    all.push(
                                        row.iter()
                                            .zip(value)
                                            .map(|(&x, &y)| if x == UNBOUND { y } else { x })
                                            .collect::<Row>(),
                                    );
                                }
                            }
                        }
                    }
                    assert_eq!(plan.result.rows, all.len());
                    let dirs: Vec<bool> = keys.iter().map(|a| a.1).collect();
                    let indices = order(all.len(), &dirs, None, |i, k| {
                        Some(dict.term(all[i][keys[k].0]).clone())
                    });
                    let mut truth = Vec::new();
                    for i in indices {
                        for &k in &projection {
                            truth.push(all[i][keys[k].0]);
                        }
                    }
                    assert_eq!(
                        plan.result
                            .finish(&dict, &keys, &projection, false, || {})
                            .unwrap(),
                        truth
                    );
                }
            }
        }
    }

    #[test]
    fn absent_non_iri_and_duplicate_seed() {
        let top = TermId(id_tag::IRI << 60);
        for (a, b, ok) in [
            (top, top, true),
            (UNBOUND, top, true),
            (top, UNBOUND, true),
            (UNBOUND, UNBOUND, false),
            (TermId(123), UNBOUND, false),
        ] {
            let mut plan = Builder::default();
            assert_eq!(
                plan.hit(1, (1, &[vec![a]]), (4, &[vec![b]]), &[(0, true)], &|| {})
                    .is_some(),
                ok
            );
        }
        let full = [65535, 1, 257, 16384];
        assert_eq!(unpack(combine(full), 4), Some(full.map(|v| v - 1)));
        assert!(unpack(65535, 2).is_none());
    }
}
