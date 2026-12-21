//! Flat producer tests share one dictionary and sorted six-index reader.
use crate::model::{Perm, TermId, TripleBatch};
use crate::storage::{Dictionary, Snapshot, StorageError};
use std::collections::HashMap;
use triplelight_rdf::{Literal, NamedNode, Term, TermRef};

pub(super) struct MemSnap {
    terms: Vec<Term>,
    ids: HashMap<Term, TermId>,
    by_perm: Vec<(Perm, Vec<[TermId; 3]>)>,
}

impl MemSnap {
    pub(super) fn new(triples: &[(Term, Term, Term)]) -> Self {
        let mut terms = Vec::new();
        let mut ids = HashMap::new();
        let mut intern = |t: &Term| -> TermId {
            if let Some(&id) = ids.get(t) {
                return id;
            }
            let idx = terms.len() as u64 + 1;
            let tag = match t {
                Term::NamedNode(_) => 1u64 << 60,
                Term::BlankNode(_) => 2u64 << 60,
                Term::Literal(_) => 3u64 << 60,
                #[cfg(feature = "rdf-12")]
                Term::Triple(_) => 4u64 << 60,
            };
            let id = TermId(tag | idx);
            terms.push(t.clone());
            ids.insert(t.clone(), id);
            id
        };
        let encoded: Vec<[TermId; 3]> = triples
            .iter()
            .map(|(s, p, o)| [intern(s), intern(p), intern(o)])
            .collect();
        let by_perm = [
            Perm::Spo,
            Perm::Pos,
            Perm::Osp,
            Perm::Sop,
            Perm::Pso,
            Perm::Ops,
        ]
        .into_iter()
        .map(|perm| {
            let o = perm.order();
            let mut rows: Vec<[TermId; 3]> = encoded.iter().map(|x| o.map(|i| x[i])).collect();
            rows.sort();
            rows.dedup();
            (perm, rows)
        })
        .collect();
        Self {
            terms,
            ids,
            by_perm,
        }
    }

    fn matching(&self, perm: Perm, prefix: &[TermId]) -> Vec<[TermId; 3]> {
        let rows = &self.by_perm.iter().find(|(p, _)| *p == perm).unwrap().1;
        let k = prefix.len();
        let lo = rows.partition_point(|r| &r[..k] < prefix);
        let hi = rows.partition_point(|r| &r[..k] <= prefix);
        rows[lo..hi].to_vec()
    }
}

impl Dictionary for MemSnap {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        Ok(self.ids.get(term).copied())
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        let idx = (id.0 & !(0xf << 60)) as usize;
        self.terms
            .get(idx - 1)
            .cloned()
            .ok_or_else(|| StorageError::other("unknown id"))
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        let t = self.resolve(id)?;
        f(t.as_ref());
        Ok(())
    }
}

impl Snapshot for MemSnap {
    fn scan<'b>(
        &'b self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'b> {
        let mut b = TripleBatch::default();
        for r in self.matching(perm, prefix) {
            for (i, id) in r.into_iter().enumerate() {
                b.cols[i].push(id);
            }
        }
        Box::new(std::iter::once(Ok(b)))
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        Ok(self.matching(perm, prefix).len() as u64)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        Ok(self
            .matching(perm, prefix)
            .into_iter()
            .map(|r| r[prefix.len()])
            .find(|id| *id >= target))
    }
}

pub(super) fn iri(s: &str) -> Term {
    Term::NamedNode(NamedNode::new_unchecked(s))
}
pub(super) fn int(n: i64) -> Term {
    Term::Literal(Literal::from(n))
}
