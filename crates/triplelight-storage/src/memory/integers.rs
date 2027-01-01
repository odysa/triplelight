//! Opt-in immutable integer encoding. No changes to serialized snapshots.
use super::*;
use triplelight_core::{
    model::id_tag,
    value_id::{decode_inline, signed, try_encode_canonical},
};
use triplelight_rdf::{TermRef, vocab::xsd};

/// Embedded RDF snapshot with canonical integers stored only in the indexes.
/// All other terms retain their lexical identity in the ordinary arena.
pub struct IntegerSnapshot(MemorySnapshot, bool);

fn encode(term: TermRef<'_>, signed: bool) -> Option<TermId> {
    match term {
        TermRef::Literal(l) if l.datatype() == xsd::INTEGER => try_encode_canonical(term),
        TermRef::Literal(l) if signed && l.datatype() == xsd::DECIMAL => signed::encode(l.value()),
        _ => None,
    }
}

impl IntegerSnapshot {
    /// Reject nested triple terms because their internal dictionary also
    /// interns components, which could assign a second ID to one integer.
    pub fn try_from_triples(
        triples: impl IntoIterator<Item = Triple>,
    ) -> Result<Self, StorageError> {
        Self::build(triples, false)
    }

    /// Additionally preserve signed decimal spellings by prefix rank.
    pub fn with_signed_decimals(
        triples: impl IntoIterator<Item = Triple>,
    ) -> Result<Self, StorageError> {
        Self::build(triples, true)
    }

    fn build(
        triples: impl IntoIterator<Item = Triple>,
        signed: bool,
    ) -> Result<Self, StorageError> {
        let checked = triples.into_iter().map(|t| {
            #[cfg(feature = "rdf-12")]
            if matches!(&t.object, Term::Triple(_)) {
                return Err(StorageError::new(
                    std::io::ErrorKind::InvalidInput,
                    "nested triple in integer snapshot",
                ));
            }
            Ok(t)
        });
        MemorySnapshot::try_build_with(checked, false, |store, t| {
            encode(t, signed).unwrap_or_else(|| store.intern(t))
        })
        .map(|inner| Self(inner, signed))
    }

    fn contains_object(&self, id: TermId) -> bool {
        !self.0.index(Perm::Osp).tail(&[id]).is_empty()
    }
}

impl Dictionary for IntegerSnapshot {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        if let Some(id) = encode(term.as_ref(), self.1) {
            return Ok(self.contains_object(id).then_some(id));
        }
        self.0.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        if matches!(id_tag::of(id), id_tag::INLINE_INT | id_tag::SIGNED_DECIMAL) {
            return decode_inline(id)
                .or_else(|| signed::decode(id))
                .filter(|_| self.contains_object(id))
                .ok_or_else(|| {
                    StorageError::new(std::io::ErrorKind::InvalidData, "unknown numeric ID")
                });
        }
        self.0.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        if matches!(id_tag::of(id), id_tag::INLINE_INT | id_tag::SIGNED_DECIMAL) {
            f(self.resolve(id)?.as_ref());
            return Ok(());
        }
        self.0.with_term(id, f)
    }
}

impl Snapshot for IntegerSnapshot {
    fn numeric_pso_order(&self) -> bool {
        true
    }
    fn integer_pos(&self, p: TermId) -> Option<&[[TermId; 2]]> {
        self.matching_tail(Perm::Pos, &[p])
    }
    #[cfg(feature = "rdf-12")]
    fn has_rdf12_terms(&self) -> bool {
        self.0.has_rdf12_terms()
    }
    fn scan<'a>(
        &'a self,
        perm: Perm,
        prefix: &[TermId],
    ) -> Box<dyn Iterator<Item = Result<TripleBatch, StorageError>> + 'a> {
        self.0.scan(perm, prefix)
    }
    fn matching_tail(&self, perm: Perm, prefix: &[TermId]) -> Option<&[[TermId; 2]]> {
        self.0.matching_tail(perm, prefix)
    }
    fn count(&self, perm: Perm, prefix: &[TermId]) -> Result<u64, StorageError> {
        self.0.count(perm, prefix)
    }
    fn seek(
        &self,
        perm: Perm,
        prefix: &[TermId],
        target: TermId,
    ) -> Result<Option<TermId>, StorageError> {
        self.0.seek(perm, prefix, target)
    }
}

#[cfg(test)]
mod tests;
