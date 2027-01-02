//! Opt-in immutable integer encoding. No changes to serialized snapshots.
use super::*;
use triplelight_core::{
    model::id_tag,
    value_id::{decode_inline, signed, try_encode_canonical},
};
use triplelight_rdf::{TermRef, vocab::xsd};

/// Embedded RDF snapshot with canonical integers stored only in the indexes.
/// All other terms retain their lexical identity in the ordinary arena.
pub struct IntegerSnapshot(MemorySnapshot, bool, Box<[Ranks]>, totals::Index);

mod totals;

struct Ranks {
    predicate: TermId,
    values: Distribution,
}

enum Distribution {
    Plain(Box<[i64]>),
    Cumulative(Box<[(i64, usize)]>),
}

// A cut just before d is 2d. The cut just after it is 2d+1.
// A fraction in (d,d+1) is stored at 2d+1, so it is excluded by
// the strict partition at that cut and included before 2(d+1).
// All finite endpoints are signed 60-bit integers. Saturate only
// beyond every supported cut, reserving MAX for comparison errors.
const LIMIT: i128 = 1 << 61;

fn cut_key(term: TermRef<'_>) -> Option<i64> {
    let l = match term {
        // Blank nodes never satisfy an integer equality or inequality.
        // Even the unbounded upper rank uses a strict partition.
        TermRef::BlankNode(_) => return Some(i64::MAX),
        TermRef::Literal(l) => l,
        _ => return None,
    };
    let text = l.value();
    let key = if l.datatype() == xsd::INTEGER {
        i128::from(text.parse::<i64>().ok()?) * 2
    } else if l.datatype() == xsd::DECIMAL {
        let (m, scale) = exact_decimal(text)?;
        return Some(decimal_key(m, scale));
    } else {
        return None;
    };
    Some(key.clamp(-LIMIT, LIMIT) as i64)
}

fn exact_decimal(text: &str) -> Option<(i128, u32)> {
    let abs = text.strip_prefix(['+', '-']).unwrap_or(text);
    let (whole, frac) = abs.split_once('.').unwrap_or((abs, ""));
    if whole.is_empty()
        || abs.ends_with('.')
        || !whole
            .bytes()
            .chain(frac.bytes())
            .all(|c| c.is_ascii_digit())
    {
        return None;
    }
    // Restrict the recognized lexical subset to exact evaluator
    // decimals (96-bit coefficient and scale at most 28).
    let frac = frac.trim_end_matches('0');
    if frac.len() > 28 {
        return None;
    }
    let coefficient = whole.bytes().chain(frac.bytes()).try_fold(0i128, |x, b| {
        let next = x * 10 + i128::from(b - b'0');
        (next < (1i128 << 96)).then_some(next)
    })?;
    Some((
        if text.starts_with('-') {
            -coefficient
        } else {
            coefficient
        },
        frac.len() as u32,
    ))
}

fn decimal_key(coefficient: i128, scale: u32) -> i64 {
    let unit = 10i128.pow(scale);
    let key = 2 * coefficient.div_euclid(unit) + i128::from(coefficient % unit != 0);
    key.clamp(-LIMIT, LIMIT) as i64
}

fn boundary(cut: (i64, bool)) -> Option<i64> {
    if !matches!(cut, (i64::MIN, false) | (i64::MAX, true))
        && !(-(1i64 << 59)..(1i64 << 59)).contains(&cut.0)
    {
        return None;
    }
    Some(cut.0.saturating_mul(2).saturating_add(i64::from(cut.1)))
}

impl Distribution {
    fn rank(&self, cut: i64) -> usize {
        match self {
            Self::Plain(v) => v.partition_point(|&x| x < cut),
            Self::Cumulative(v) => {
                let n = v.partition_point(|&(x, _)| x < cut);
                v[..n].last().map_or(0, |&(_, end)| end)
            }
        }
    }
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
        if count == 0 {
            return Ok(None);
        }
        let bands = [&rows[..start], &rows[end..a], &rows[b..]];
        let runs = || {
            bands
                .into_iter()
                .flat_map(|band| band.chunk_by(|x, y| x[0] == y[0]))
        };
        let terms = runs().count();
        let compact = terms * size_of::<(i64, usize)>() < count * size_of::<i64>();
        let payload = if compact {
            terms * size_of::<(i64, usize)>()
        } else {
            count * size_of::<i64>()
        };
        if payload > remaining.saturating_sub(size_of::<Self>()) {
            return Ok(None);
        }
        let mut values = Vec::with_capacity(if compact { 0 } else { count });
        let mut weights = Vec::with_capacity(if compact { terms } else { 0 });
        for run in runs() {
            let mut number = None;
            snapshot.with_term(run[0][0], &mut |term| {
                number = cut_key(term);
            })?;
            let Some(value) = number else { return Ok(None) };
            if compact {
                weights.push((value, run.len()));
            } else {
                values.resize(values.len() + run.len(), value);
            }
        }
        let values = if compact {
            weights.sort_unstable_by_key(|&(v, _)| v);
            let mut sum = 0;
            for (_, end) in &mut weights {
                sum += *end;
                *end = sum;
            }
            Distribution::Cumulative(weights.into_boxed_slice())
        } else {
            values.sort_unstable();
            Distribution::Plain(values.into_boxed_slice())
        };
        Ok(Some(Self { predicate, values }))
    }

    fn bytes(&self) -> usize {
        size_of::<Self>()
            + match &self.values {
                Distribution::Plain(v) => size_of_val(&**v),
                Distribution::Cumulative(v) => size_of_val(&**v),
            }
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
        .map(|inner| Self(inner, signed, Box::default(), totals::Index::default()))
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
    fn integer_residual_count(
        &self,
        p: TermId,
        cuts: std::ops::Range<(i64, bool)>,
    ) -> Option<usize> {
        let i = self
            .2
            .binary_search_by_key(&p, |entry| entry.predicate)
            .ok()?;
        let index = &self.2[i].values;
        Some(
            index
                .rank(boundary(cuts.end)?)
                .saturating_sub(index.rank(boundary(cuts.start)?)),
        )
    }
    fn decimal_subtotals(
        &self,
        p: TermId,
        cuts: std::ops::Range<(i64, bool)>,
        emit: &mut dyn FnMut(i128, u32, usize),
    ) -> bool {
        self.3.visit(p, cuts, emit).is_some()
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
