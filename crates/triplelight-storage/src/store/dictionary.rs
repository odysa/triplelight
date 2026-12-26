//! One dictionary for all graphs in a transaction. Resolve an existing
//! term before assigning any value ID, even when upgrading an older base.
use crate::model::{TermId, id_tag};
use crate::storage::{Dictionary, Snapshot, StorageError};
use std::collections::HashMap;
use triplelight_rdf::{Term, TermRef};

const DELTA_TAG: u64 = id_tag::DELTA;

#[derive(Default, Clone)]
pub(super) struct Additions {
    terms: HashMap<Term, TermId>,
    rev: Vec<Term>,
    // An inline value takes no slot in rev. Remember where it was
    // introduced so replay and checked reductions can recover that order.
    inline: HashMap<TermId, (TermId, usize)>,
}

impl Additions {
    pub(super) fn over<'a>(&'a self, base: &'a dyn Snapshot) -> DictRef<'a> {
        DictRef { base, delta: self }
    }

    pub(super) fn source_order(
        &self,
        base: &dyn Snapshot,
        ids: &mut [(TermId, u64)],
    ) -> Result<Option<u64>, StorageError> {
        let cut = ids.partition_point(|entry| id_tag::of(entry.0) != DELTA_TAG);
        let (original, delta) = ids.split_at_mut(cut);
        let Some(ceiling) = base.iri_source_order(original)? else {
            return Ok(None);
        };
        let Some(next) = ceiling.checked_add(self.rev.len() as u64) else {
            return Ok(None);
        };
        for (id, rank) in delta {
            let offset = id.0 & ((1 << 60) - 1);
            if id_tag::of(*id) != DELTA_TAG
                || !matches!(self.rev.get(offset as usize), Some(Term::NamedNode(_)))
            {
                return Ok(None);
            }
            *rank = ceiling + offset;
        }
        Ok(Some(next))
    }

    /// The overlay dictionary is append-only until compaction.
    pub(super) fn extends(&self, previous: &Self) -> bool {
        self.terms.len() > previous.terms.len()
    }

    pub(super) fn has_values(&self) -> bool {
        !self.inline.is_empty()
    }

    pub(super) fn inline_position(&self, id: TermId) -> Option<(TermId, usize)> {
        self.inline.get(&id).copied()
    }

    pub(super) fn replay_key(&self, [s, p, o]: [TermId; 3]) -> (TermId, TermId, TermId, usize) {
        let (slot, ordinal) = self.inline_position(o).unwrap_or((o, usize::MAX));
        (s, p, slot, ordinal)
    }

    // Work has resolved the term against the current graph dictionary
    // and, for an RDF 1.2 triple term, already interned its components.
    pub(super) fn insert_new(&mut self, term: Term, values: bool) -> TermId {
        let slot = TermId((DELTA_TAG << 60) | self.rev.len() as u64);
        let id = if values && let Some(id) = triplelight_core::value_id::try_encode_canonical(&term)
        {
            self.inline.insert(id, (slot, self.inline.len()));
            id
        } else {
            self.rev.push(term.clone());
            slot
        };
        self.terms.insert(term, id);
        id
    }
}

/// The dictionary of a base plus a delta: base terms first, then terms first seen in the delta. Shared by the
/// default graph (`Overlay`) and every named graph view.
#[derive(Clone, Copy)]
pub(super) struct DictRef<'a> {
    base: &'a dyn Snapshot,
    delta: &'a Additions,
}

impl DictRef<'_> {
    fn inline_delta(&self, id: TermId) -> Option<Term> {
        if !self.delta.has_values() {
            return None;
        }
        triplelight_core::value_id::decode_inline(id)
    }

    fn delta_term(&self, id: TermId) -> Result<&Term, StorageError> {
        self.delta
            .rev
            .get((id.0 & !(0xf << 60)) as usize)
            .ok_or_else(|| StorageError::other("unknown delta term ID"))
    }
}

impl Dictionary for DictRef<'_> {
    /// A base ID is answered by the base (one block read on a disk base with the `triple_terms` table); a delta
    /// triple term's parts were interned with it, so the default lookup finds them.
    #[cfg(feature = "rdf-12")]
    fn triple_term_parts(&self, id: TermId) -> Result<Option<[TermId; 3]>, StorageError> {
        if id.0 >> 60 != DELTA_TAG {
            return self.base.triple_term_parts(id);
        }
        let Term::Triple(t) = self.delta_term(id)? else {
            return Ok(None);
        };
        let t = (**t).clone();
        let part = |term: Term| {
            self.lookup(&term)?
                .ok_or_else(|| StorageError::other("triple-term part missing from the dictionary"))
        };
        Ok(Some([
            part(t.subject.into())?,
            part(t.predicate.into())?,
            part(t.object)?,
        ]))
    }
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        Ok(self
            .base
            .lookup(term)?
            .or_else(|| self.delta.terms.get(term).copied()))
    }
    fn iri_ids_in_text_order(&self) -> bool {
        self.base.iri_ids_in_text_order()
    }
    /// The base's literal IDs keep their order; inline values and new delta terms are outside
    /// every range this returns (callers cover them separately).
    fn literal_text_bound(&self, text: &str, strict: bool) -> Result<Option<TermId>, StorageError> {
        self.base.literal_text_bound(text, strict)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        if let Some(t) = self.inline_delta(id) {
            return Ok(t);
        }
        if id.0 >> 60 == DELTA_TAG {
            Ok(self.delta_term(id)?.clone())
        } else {
            self.base.resolve(id)
        }
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        if let Some(t) = self.inline_delta(id) {
            f(t.as_ref());
            return Ok(());
        }
        if id.0 >> 60 == DELTA_TAG {
            f(self.delta_term(id)?.as_ref());
            Ok(())
        } else {
            self.base.with_term(id, f)
        }
    }
    fn with_terms(
        &self,
        ids: &[TermId],
        f: &mut dyn FnMut(usize, TermRef<'_>),
    ) -> Result<(), StorageError> {
        // Delta terms are in memory; pass base IDs to the base in one batch, keeping input positions.
        let (mut base_ids, mut base_pos) = (Vec::new(), Vec::new());
        for (i, &id) in ids.iter().enumerate() {
            if let Some(t) = self.inline_delta(id) {
                f(i, t.as_ref());
                continue;
            }
            if id.0 >> 60 == DELTA_TAG {
                f(i, self.delta_term(id)?.as_ref())
            } else {
                base_ids.push(id);
                base_pos.push(i)
            }
        }
        self.base
            .with_terms(&base_ids, &mut |j, t| f(base_pos[j], t))
    }
}
