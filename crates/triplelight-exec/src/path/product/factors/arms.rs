//! Charge each prefix scan and each candidate before expanding it. Only
//! completed witnesses are kept. A refusal discards the whole attempt.
use crate::bgp::choose_perm;
use crate::path::{Row, Slot, Snapshot, TermId, UNBOUND, storage_failure};

const STEPS: usize = 1 << 20;
const WITNESS_BYTES: usize = 32 << 20;

pub(super) type Pattern = [Slot; 3];

pub(super) struct Witnesses<'a, S: ?Sized, C> {
    graph: &'a S,
    poll: C,
    remaining: usize,
    rows: usize,
}

impl<'a, S: Snapshot + ?Sized, C: Fn()> Witnesses<'a, S, C> {
    pub(super) fn new(graph: &'a S, width: usize, poll: C) -> Self {
        let stride = size_of::<Row>() + width * size_of::<TermId>();
        Self {
            graph,
            poll,
            remaining: STEPS,
            rows: WITNESS_BYTES / stride,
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
            self.rows = self.rows.checked_sub(1)?;
            out.try_reserve(1).ok()?;
            out.push(row.clone());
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
        let mut query = Witnesses::new(&graph, 3, || {});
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
        query.rows = 1;
        assert!(query.read(&same, seed.clone(), 2).is_none());
        query.rows = 2;
        query.remaining = 1;
        assert!(query.read(&same, seed, 2).is_none());
    }
}
