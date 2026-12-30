//! Read-only snapshot of a predicate-partitioned incidence image.
//!
//! This experimental format is a single RDF 1.1 default graph. Its two
//! files form one immutable unit. The experiment verifies their paired
//! identities externally before opening the snapshot.

use crate::lazy_dictionary::{DictionaryCache, LazyIndex, Order, UNIFIED_FILE};
use crate::model::{Perm, TermId, TripleBatch, id_tag};
use crate::{Dictionary, Probe, Snapshot};
use std::{io, ops::Range, path::Path};
use triplelight_core::storage::ObjectMemo;
use triplelight_rdf::{Term, TermRef};

mod access;
mod relation;
#[cfg(test)]
mod tests;

/// A frozen graph backed solely by its bidirectional relations and dictionary.
///
/// Cancellation callbacks must not block on other storage operations.
/// A reentrant cold frame lookup on the loading thread returns
/// [io::ErrorKind::WouldBlock] instead of waiting for initialization.
pub struct IncidenceSnapshot {
    table: relation::Table,
    dictionary: LazyIndex,
    memo: ObjectMemo,
    run_mode: Option<relation::RunMode>,
}

impl IncidenceSnapshot {
    /// Opt in to this read-only backend for a research run. Never guess the format.
    pub fn open_if_requested(dir: impl AsRef<Path>) -> io::Result<Option<Self>> {
        match std::env::var_os("TL_SEGMENT_STORE").as_deref() {
            None => Ok(None),
            Some(s) if s == "1" => Self::open(dir).map(Some),
            Some(_) => Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected TL_SEGMENT_STORE=1 or unset",
            )),
        }
    }

    /// Open the two read-only files of a preverified, immutable RDF 1.1 image.
    /// The caller must ensure that the dictionary and graph use the same IDs.
    pub fn open(dir: impl AsRef<Path>) -> io::Result<Self> {
        let dir = dir.as_ref();
        let dictionary = LazyIndex::open_shared(
            &dir.join(UNIFIED_FILE),
            Order::Unified,
            DictionaryCache::with_shares(7),
        )?;
        let table = relation::Table::open(&dir.join("graph.seg"))?;
        Ok(Self {
            table,
            dictionary,
            memo: ObjectMemo::default(),
            run_mode: relation::RunMode::requested(),
        })
    }
}

impl Dictionary for IncidenceSnapshot {
    fn lookup(&self, term: &Term) -> io::Result<Option<TermId>> {
        Ok(self
            .dictionary
            .find_term(term.to_string().as_bytes())?
            .map(|entry| entry.0))
    }

    fn resolve(&self, id: TermId) -> io::Result<Term> {
        let mut result = None;
        self.with_term(id, &mut |term| result = Some(term.into_owned()))?;
        result.ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "missing dictionary term"))
    }

    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> io::Result<()> {
        self.dictionary.with_id(id, f)
    }

    fn with_terms(&self, ids: &[TermId], f: &mut dyn FnMut(usize, TermRef<'_>)) -> io::Result<()> {
        self.dictionary.with_ids(ids, f)
    }

    fn iri_ids_in_text_order(&self) -> bool {
        true
    }

    fn literal_text_bound(&self, text: &str, strict: bool) -> io::Result<Option<TermId>> {
        let bound = self
            .dictionary
            .text_lower_bound(id_tag::LITERAL, text.as_bytes(), strict)?;
        Ok(Some(bound.unwrap_or(TermId((id_tag::LITERAL + 1) << 60))))
    }
}

impl Snapshot for IncidenceSnapshot {
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        access::scan(&self.table, perm, prefix, None)
    }

    fn scan_from<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
        from: TermId,
    ) -> Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a> {
        access::scan(&self.table, perm, prefix, Some(from))
    }

    fn first_keys(&self, perm: Perm) -> io::Result<Vec<TermId>> {
        access::first_keys(&self.table, perm)
    }

    fn prefix_profile(
        &self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Option<triplelight_core::storage::PrefixProfile> {
        match (perm, prefix) {
            (Perm::Pso | Perm::Pos, [p]) => self.table.profile(p.0),
            _ => None,
        }
    }

    fn count(&self, perm: Perm, prefix: &[TermId]) -> io::Result<u64> {
        access::count(&self.table, perm, prefix)
    }

    fn seek(&self, perm: Perm, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        access::seek(&self.table, perm, prefix, target)
    }

    fn prepare_predicate(&self, predicate: TermId, check: &dyn Fn()) -> io::Result<()> {
        if let Some(i) = self.table.find(predicate.0) {
            self.table.get_checked(i, check)?;
        }
        Ok(())
    }

    fn visit_tail_ranks(
        &self,
        perm: Perm,
        prefix: &[TermId; 2],
        degree: u64,
        ranges: &[Range<u64>],
        check: &dyn Fn(),
        emit: &mut dyn FnMut(u64, TermId),
    ) -> io::Result<bool> {
        access::visit(&self.table, perm, prefix, degree, ranges, check, emit)?;
        Ok(true)
    }

    fn visit_weighted_pso(
        &self,
        predicates: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        check: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<Option<triplelight_core::storage::WeightedPage>> {
        self.table
            .weighted::<false>(predicates, offset, limit, reserve, check, emit)
            .map(Some)
    }

    fn visit_sparse_pso(
        &self,
        predicates: [TermId; 2],
        offset: usize,
        limit: usize,
        reserve: &mut dyn FnMut(usize) -> bool,
        check: &dyn Fn(),
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<Option<triplelight_core::storage::WeightedPage>> {
        self.table
            .weighted::<true>(predicates, offset, limit, reserve, check, emit)
            .map(Some)
    }

    fn probe(&self, perm: Perm) -> Box<dyn Probe + '_> {
        Box::new(Cursor(self, perm))
    }

    fn try_probe(
        &self,
        perm: Perm,
        reserve: &mut dyn FnMut(usize) -> bool,
    ) -> Option<Box<dyn Probe + '_>> {
        if let Some(mode) = self.run_mode
            && matches!(perm, Perm::Pso | Perm::Pos)
        {
            return mode.open(&self.table, perm == Perm::Pos, reserve);
        }
        reserve(size_of::<Cursor<'_>>()).then(|| self.probe(perm))
    }

    fn object_memo(&self) -> Option<&ObjectMemo> {
        Some(&self.memo)
    }
}

// Full adjacency visits should enumerate a single contiguous range, avoiding
// the default repeated lower-bound search for each subsequent subject/object.
struct Cursor<'a>(&'a IncidenceSnapshot, Perm);

impl Probe for Cursor<'_> {
    fn count(&mut self, prefix: &[TermId]) -> io::Result<u64> {
        self.0.count(self.1, prefix)
    }

    fn seek(&mut self, prefix: &[TermId], target: TermId) -> io::Result<Option<TermId>> {
        self.0.seek(self.1, prefix, target)
    }

    fn visit(&mut self, prefix: &[TermId; 2], emit: &mut dyn FnMut(TermId)) -> io::Result<()> {
        access::visit_all(&self.0.table, self.1, prefix, emit)
    }
}
