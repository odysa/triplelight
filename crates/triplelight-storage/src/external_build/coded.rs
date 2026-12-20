//! Ingest a graph whose source has already assigned integer codes to its terms.
//! Term sorting is proportional to the source dictionary, even for a long stream
//! of triples in arbitrary order. The destination still owns the ID assignment.
use super::{Builder, DirectMap, MEMORY, Rows, bad, budget_mb, permutation::TripleLayout};
use crate::model::{TermId, id_tag};
use std::io::{self, Write};
use std::path::Path;
use triplelight_rdf::Term;

/// Build a new default-graph snapshot from an ordered sequence of RDF terms and
/// zero-based `[subject, predicate, object]` codes into that sequence.
///
/// Every source code must be used. Equal terms may have different codes. As for
/// N-Triples, repeated triples collapse to one. Terms are consumed before any
/// triples, so a reader can discard its dictionary before opening its edge stream.
/// Index construction uses at most `workers` threads. The translation needs
/// eight bytes and one bit per source code within the advisory build budget.
/// If this does not fit, the call fails without publishing a manifest.
pub fn from_dictionary(
    dir: &Path,
    terms: impl IntoIterator<Item = io::Result<Term>>,
    triples: impl IntoIterator<Item = io::Result<[u32; 3]>>,
    workers: usize,
) -> io::Result<()> {
    if workers == 0 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "zero index workers",
        ));
    }
    let budget = budget_mb().saturating_mul(1 << 20);
    std::fs::create_dir(dir)?;
    let mut builder = Builder::with_budget(dir, MEMORY.min(budget))?;
    let mut count = 0usize;
    for term in terms {
        let code = u32::try_from(count).map_err(|_| bad("too many source terms"))?;
        builder.push_terms([term?.to_string()], u64::from(code))?;
        count = count
            .checked_add(1)
            .ok_or_else(|| bad("source term count overflow"))?;
    }
    let rows = Rows::Dictionary(Input {
        count,
        triples: &mut triples.into_iter(),
    });
    builder.finish_rows(dir, budget, rows, workers)
}

pub(super) struct Input<'a> {
    count: usize,
    triples: &'a mut dyn Iterator<Item = io::Result<[u32; 3]>>,
}

fn zeroes(n: usize) -> io::Result<Vec<u64>> {
    let mut values = Vec::new();
    values.try_reserve_exact(n).map_err(io::Error::other)?;
    values.resize(n, 0);
    Ok(values)
}

impl Input<'_> {
    pub(super) fn translation(&self, budget: usize) -> io::Result<DirectMap> {
        let words = self.count.checked_add(self.count.div_ceil(64));
        if words.is_none_or(|n| n > budget / size_of::<u64>()) {
            return Err(bad("source dictionary translation exceeds build budget"));
        }
        Ok(DirectMap(vec![zeroes(self.count)?]))
    }

    pub(super) fn write(
        self,
        mut map: DirectMap,
        out: &mut impl Write,
        layout: &mut TripleLayout,
    ) -> io::Result<u64> {
        let table = map.0.pop().ok_or_else(|| bad("empty code translation"))?;
        if table.len() != self.count || table.contains(&0) {
            return Err(bad("incomplete code translation"));
        }
        let mut seen = zeroes(self.count.div_ceil(64))?;
        let mut count = 0u64;
        for row in self.triples {
            let mut ids = [0; 3];
            for (dst, code) in ids.iter_mut().zip(row?) {
                let i = code as usize;
                *dst = *table
                    .get(i)
                    .ok_or_else(|| bad("triple refers to unknown source code"))?;
                seen[i / 64] |= 1 << (i % 64);
            }
            if !matches!(id_tag::of(TermId(ids[0])), id_tag::IRI | id_tag::BLANK_NODE)
                || id_tag::of(TermId(ids[1])) != id_tag::IRI
            {
                return Err(bad("invalid RDF subject or predicate in coded triple"));
            }
            layout.write(out, ids)?;
            count = count
                .checked_add(1)
                .ok_or_else(|| bad("coded triple count overflow"))?;
        }
        if seen
            .iter()
            .map(|word| word.count_ones() as usize)
            .sum::<usize>()
            != self.count
        {
            return Err(bad("unused source dictionary code"));
        }
        Ok(count)
    }
}
