//! Opt-in immutable integer encoding. No changes to serialized snapshots.
use super::*;
use triplelight_core::{
    model::id_tag,
    value_id::{decode_inline, try_encode_canonical},
};
use triplelight_rdf::{TermRef, vocab::xsd};

/// Embedded RDF snapshot with canonical integers stored only in the indexes.
/// All other terms retain their lexical identity in the ordinary arena.
pub struct IntegerSnapshot(MemorySnapshot);

fn encode(term: TermRef<'_>) -> Option<TermId> {
    match term {
        TermRef::Literal(l) if l.datatype() == xsd::INTEGER => try_encode_canonical(term),
        _ => None,
    }
}

impl IntegerSnapshot {
    /// Reject nested triple terms because their internal dictionary also
    /// interns components, which could assign a second ID to one integer.
    pub fn try_from_triples(
        triples: impl IntoIterator<Item = Triple>,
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
            encode(t).unwrap_or_else(|| store.intern(t))
        })
        .map(Self)
    }

    fn contains_object(&self, id: TermId) -> bool {
        !self.0.index(Perm::Osp).tail(&[id]).is_empty()
    }
}

impl Dictionary for IntegerSnapshot {
    fn lookup(&self, term: &Term) -> Result<Option<TermId>, StorageError> {
        if let Some(id) = encode(term.as_ref()) {
            return Ok(self.contains_object(id).then_some(id));
        }
        self.0.lookup(term)
    }
    fn resolve(&self, id: TermId) -> Result<Term, StorageError> {
        if id_tag::of(id) == id_tag::INLINE_INT {
            return decode_inline(id)
                .filter(|_| self.contains_object(id))
                .ok_or_else(|| {
                    StorageError::new(std::io::ErrorKind::InvalidData, "unknown integer ID")
                });
        }
        self.0.resolve(id)
    }
    fn with_term(&self, id: TermId, f: &mut dyn FnMut(TermRef<'_>)) -> Result<(), StorageError> {
        if id_tag::of(id) == id_tag::INLINE_INT {
            f(self.resolve(id)?.as_ref());
            return Ok(());
        }
        self.0.with_term(id, f)
    }
}

impl Snapshot for IntegerSnapshot {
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
