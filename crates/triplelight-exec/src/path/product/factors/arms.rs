//! Charge each prefix scan and each candidate before expanding it. Only
//! completed witnesses are kept. A refusal discards the whole attempt.
use crate::bgp::choose_perm;
use crate::path::{Row, Slot, Snapshot, TermId, UNBOUND, storage_failure};

const STEPS: usize = 1 << 20;
pub(super) const WITNESS_BYTES: usize = 32 << 20;

// Charge retained row-buffer capacities, including spare outer headers.
// Seeds and both arms share one allowance across the attempt. The expanded
// control has its own. Neither allowance covers indexes or allocator overhead.
pub(super) struct RowSpace {
    remaining: usize,
}

impl Default for RowSpace {
    fn default() -> Self {
        Self {
            remaining: WITNESS_BYTES,
        }
    }
}

impl RowSpace {
    pub(super) fn push<'a>(
        &mut self,
        rows: &'a mut Vec<Row>,
        values: &[TermId],
    ) -> Option<&'a mut Row> {
        let payload = size_of_val(values);
        let old = rows.capacity();
        if rows.len() == old {
            // Start with four headers as in the old Vec growth path.
            // Clamp doubling to leave room for the IDs of each new row.
            let room = self.remaining / (size_of::<Row>() + payload);
            let grow = old.max(4).min(room);
            if grow == 0 {
                return None;
            }
            rows.try_reserve_exact(grow).ok()?;
            self.remaining = self
                .remaining
                .checked_sub((rows.capacity() - old) * size_of::<Row>())?;
        }
        if payload > self.remaining {
            return None;
        }
        let mut copy = Row::new();
        copy.try_reserve_exact(values.len()).ok()?;
        copy.extend_from_slice(values);
        self.remaining = self
            .remaining
            .checked_sub(copy.capacity() * size_of::<TermId>())?;
        rows.push(copy);
        rows.last_mut()
    }
}

pub(super) type Pattern = [Slot; 3];

pub(super) struct Witnesses<'a, S: ?Sized, C> {
    graph: &'a S,
    poll: C,
    remaining: usize,
    space: RowSpace,
}

impl<'a, S: Snapshot + ?Sized, C: Fn()> Witnesses<'a, S, C> {
    pub(super) fn new(graph: &'a S, poll: C) -> Self {
        Self {
            graph,
            poll,
            remaining: STEPS,
            space: RowSpace::default(),
        }
    }

    pub(super) fn read(
        &mut self,
        patterns: &[Pattern],
        mut row: Row,
        limit: usize,
    ) -> Option<Vec<Row>> {
        let mut out = Vec::new();
        self.walk(patterns, &mut row, &mut out, limit)?;
        Some(out)
    }

    fn walk(
        &mut self,
        patterns: &[Pattern],
        row: &mut Row,
        out: &mut Vec<Row>,
        limit: usize,
    ) -> Option<()> {
        let Some((pattern, tail)) = patterns.split_first() else {
            if out.len() == limit {
                return None;
            }
            self.space.push(out, row)?;
            return Some(());
        };
        self.remaining = self.remaining.checked_sub(1)?;
        (self.poll)();
        let fixed = pattern.map(|slot| match slot {
            Slot::Const(id) => id,
            Slot::Var(i) => (row[i] != UNBOUND).then_some(row[i]),
        });
        if pattern.contains(&Slot::Const(None)) {
            return Some(());
        }
        let (perm, key, n) = choose_perm(&fixed);
        let order = perm.order();
        for batch in self.graph.scan(perm, &key[..n]) {
            (self.poll)();
            let b = batch.unwrap_or_else(|e| storage_failure(e));
            self.remaining = self.remaining.checked_sub(b.len())?;
            let triples = b.cols[0].iter().zip(b.cols[1].iter()).zip(b.cols[2].iter());
            for (i, ((&a, &b), &c)) in triples.enumerate() {
                let tuple = [a, b, c];
                if i.is_multiple_of(1024) {
                    (self.poll)();
                }
                let mut matches = true;
                for (j, &pos) in order.iter().enumerate().skip(n) {
                    let Slot::Var(col) = pattern[pos] else {
                        unreachable!()
                    };
                    let id = tuple[j];
                    // A variable may occupy two or three positions.
                    if row[col] != UNBOUND && row[col] != id {
                        matches = false;
                        break;
                    }
                    row[col] = id;
                }
                if matches {
                    self.walk(tail, row, out, limit)?;
                }
                // Suffix variables were unbound on entry. Never touch prefix
                // bindings supplied by the separator or by a preceding scan.
                for &pos in &order[n..] {
                    if let Slot::Var(col) = pattern[pos] {
                        row[col] = UNBOUND;
                    }
                }
            }
        }
        Some(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::storage::Dictionary;
    use crate::views::fixture::{MemSnap, iri};
    use Slot::{Const, Var};

    #[test]
    fn repeated_slots_and_prefixes_preserve_witnesses() {
        let a = iri("urn:a");
        let b = iri("urn:b");
        let p = iri("urn:p");
        let graph = MemSnap::new(&[
            (a.clone(), p.clone(), b.clone()),
            (a.clone(), p.clone(), a.clone()),
            (b.clone(), p.clone(), b.clone()),
            (b.clone(), b.clone(), b.clone()),
        ]);
        let id = |s| graph.lookup(&s).unwrap().unwrap();
        let (a, b, p) = (id(a), id(b), id(p));
        let mut query = Witnesses::new(&graph, || {});
        let seed = vec![UNBOUND; 3];
        let same = [[Var(0), Const(Some(p)), Var(0)]];
        let rows = query.read(&same, seed.clone(), 2).unwrap();
        assert_eq!(rows.len(), 2);
        assert!(rows.contains(&vec![a, UNBOUND, UNBOUND]));
        assert!(rows.contains(&vec![b, UNBOUND, UNBOUND]));
        let fields = [[Var(0), Var(0), Var(0)]];
        assert_eq!(
            query.read(&fields, seed.clone(), 1),
            Some(vec![vec![b, UNBOUND, UNBOUND]])
        );
        let tail = [[Var(0), Var(1), Var(2)], [Var(2), Const(Some(p)), Var(0)]];
        let given = vec![a, p, UNBOUND];
        assert_eq!(query.read(&tail, given, 2), Some(vec![vec![a, p, a]]));
        assert!(query.read(&same, seed.clone(), 1).is_none());
        assert_eq!(
            query.read(&[[Var(2), Const(None), Var(1)]], seed.clone(), 0),
            Some(vec![])
        );
        query.space.remaining = size_of::<Row>() + size_of_val(seed.as_slice());
        assert!(query.read(&same, seed.clone(), 2).is_none());
        query.space = RowSpace::default();
        query.remaining = 1;
        assert!(query.read(&same, seed, 2).is_none());
    }

    #[test]
    fn spare_headers_reduce_the_other_arms_allowance() {
        let row = [TermId(1); 6];
        let cap = 10 * (size_of::<Row>() + size_of_val(&row));
        let mut space = RowSpace { remaining: cap };
        let mut left = Vec::new();
        let mut right = Vec::new();
        for _ in 0..5 {
            space.push(&mut left, &row).unwrap();
        }
        assert!(left.capacity() > left.len());
        while space.push(&mut right, &row).is_some() {}
        let held = [&left, &right]
            .into_iter()
            .map(|bag| {
                bag.capacity() * size_of::<Row>()
                    + bag
                        .iter()
                        .map(|r| r.capacity() * size_of::<TermId>())
                        .sum::<usize>()
            })
            .sum::<usize>();
        assert_eq!(held + space.remaining, cap);
        assert!(left.len() + right.len() < 10);
        assert!(right.iter().all(|r| r.as_slice() == row));
    }
}
