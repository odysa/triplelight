//! Opt-in immutable integer encoding. No changes to serialized snapshots.
use super::*;
use triplelight_core::{
    model::id_tag,
    value_id::{decode_inline, signed, try_encode_canonical},
};
use triplelight_rdf::{TermRef, vocab::xsd};

/// Embedded RDF snapshot with canonical integers stored only in the indexes.
/// All other terms retain their lexical identity in the ordinary arena.
pub struct IntegerSnapshot(MemorySnapshot, bool, Box<[Ranks]>);

struct Ranks {
    predicate: TermId,
    values: Box<[i64]>,
}

impl Ranks {
    fn build(
        snapshot: &MemorySnapshot,
        predicate: TermId,
        rows: &[[TermId; 2]],
        remaining: usize,
    ) -> Result<Option<Self>, StorageError> {
        // Use the tag boundaries even on a pure predicate. Never visit
        // the potentially much larger inline band at construction time.
        let start = rows.partition_point(|r| id_tag::of(r[0]) < id_tag::INLINE_INT);
        let end = rows.partition_point(|r| id_tag::of(r[0]) <= id_tag::INLINE_INT);
        let a = rows.partition_point(|r| id_tag::of(r[0]) < id_tag::SIGNED_DECIMAL);
        let b = rows.partition_point(|r| id_tag::of(r[0]) <= id_tag::SIGNED_DECIMAL);
        let count = rows.len() - (end - start) - (b - a);
        if count == 0 || count > remaining.saturating_sub(size_of::<Self>()) / size_of::<i64>() {
            return Ok(None);
        }
        let mut values = Vec::with_capacity(count);
        for band in [&rows[..start], &rows[end..a], &rows[b..]] {
            for run in band.chunk_by(|x, y| x[0] == y[0]) {
                let mut number = None;
                snapshot.with_term(run[0][0], &mut |term| {
                    if let TermRef::Literal(l) = term
                        && l.datatype() == xsd::INTEGER
                    {
                        number = l.value().parse::<i64>().ok();
                    }
                })?;
                let Some(value) = number else { return Ok(None) };
                values.resize(values.len() + run.len(), value);
            }
        }
        values.sort_unstable();
        Ok(Some(Self {
            predicate,
            values: values.into_boxed_slice(),
        }))
    }

    fn bytes(&self) -> usize {
        size_of::<Self>() + size_of_val(&*self.values)
    }
}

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
        .map(|inner| Self(inner, signed, Box::default()))
    }

    /// Opt into a snapshot-local range-count accelerator. Admit whole
    /// predicates in POS order within the retained payload budget, including
    /// directory entries. Excludes allocator overhead and temporary buffers.
    pub fn with_residual_ranks(mut self, mut bytes: usize) -> Result<Self, StorageError> {
        self.2 = Box::default();
        let mut index = Vec::new();
        for (p, rows) in self.0.index(Perm::Pos).groups() {
            if bytes < size_of::<Ranks>() + size_of::<i64>() {
                break;
            }
            if let Some(entry) = Ranks::build(&self.0, p, rows, bytes)? {
                bytes -= entry.bytes();
                index.push(entry);
            }
        }
        self.2 = index.into_boxed_slice();
        Ok(self)
    }

    /// Retained bytes charged to the optional rank index.
    pub fn residual_rank_bytes(&self) -> usize {
        self.2.iter().map(Ranks::bytes).sum()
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
    fn integer_residuals(&self, p: TermId) -> Option<&[i64]> {
        let i = self
            .2
            .binary_search_by_key(&p, |entry| entry.predicate)
            .ok()?;
        Some(&self.2[i].values)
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
