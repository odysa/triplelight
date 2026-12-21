//! Ingest a graph whose source has already assigned integer codes to its terms.
//! Term sorting is proportional to the source dictionary, even for a long stream
//! of triples in arbitrary order. The destination still owns the ID assignment.
use super::{Builder, MEMORY, Rows, bad, budget_mb, permutation::TripleLayout};
use crate::base_format::{COMPACT_TERMS, compact_id, expand_id};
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
/// `TL_BUILD_CODES=compact` uses four bytes and one bit when the source
/// bounds the destination dictionary to at most 2^29 entries.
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
    let mut compact = std::env::var("TL_BUILD_CODES").as_deref() == Ok("compact");
    for term in terms {
        let code = u32::try_from(count).map_err(|_| bad("too many source terms"))?;
        let text = term?.to_string();
        // Recursive triple-term components may have no source code. Keep
        // full-width entries unless the code count bounds all ordinals.
        compact &= !text.starts_with("<<(");
        builder.push_terms([text], u64::from(code))?;
        count = count
            .checked_add(1)
            .ok_or_else(|| bad("source term count overflow"))?;
    }
    let rows = Rows::Dictionary(Input {
        count,
        compact: compact && count as u64 <= COMPACT_TERMS,
        triples: &mut triples.into_iter(),
    });
    builder.finish_rows(dir, budget, rows, workers)
}

pub(super) struct Input<'a> {
    count: usize,
    compact: bool,
    triples: &'a mut dyn Iterator<Item = io::Result<[u32; 3]>>,
}

fn zeroes<T: Copy + Default>(n: usize) -> io::Result<Vec<T>> {
    let mut values = Vec::new();
    values.try_reserve_exact(n).map_err(io::Error::other)?;
    values.resize(n, T::default());
    Ok(values)
}

pub(super) enum Translation {
    Compact(Vec<u32>),
    Wide(Vec<u64>),
}

impl Translation {
    pub(super) fn assign(&mut self, code: u64, term: TermId) -> io::Result<()> {
        fn insert<T: Default + Eq>(table: &mut [T], index: usize, value: T) -> io::Result<()> {
            let slot = table
                .get_mut(index)
                .ok_or_else(|| bad("invalid term assignment"))?;
            if *slot != T::default() {
                return Err(bad("duplicate term assignment"));
            }
            *slot = value;
            Ok(())
        }
        let i = usize::try_from(code).map_err(|_| bad("invalid term assignment"))?;
        match self {
            Self::Compact(ids) => insert(
                ids,
                i,
                compact_id(term.0).ok_or_else(|| bad("dictionary ID exceeds scratch width"))?,
            ),
            Self::Wide(ids) => insert(ids, i, term.0),
        }
    }
}

impl Input<'_> {
    pub(super) fn translation(&self, budget: usize) -> io::Result<Translation> {
        let width = if self.compact {
            size_of::<u32>()
        } else {
            size_of::<u64>()
        };
        let bitmap = self.count.div_ceil(64) * size_of::<u64>();
        if budget < bitmap || self.count > (budget - bitmap) / width {
            return Err(bad("source dictionary translation exceeds build budget"));
        }
        if self.compact {
            Ok(Translation::Compact(zeroes(self.count)?))
        } else {
            Ok(Translation::Wide(zeroes(self.count)?))
        }
    }

    pub(super) fn write(
        self,
        map: Translation,
        out: &mut impl Write,
        layout: &mut TripleLayout,
    ) -> io::Result<u64> {
        match map {
            Translation::Compact(ids) => self.translate(&ids, expand_id, out, layout),
            Translation::Wide(ids) => self.translate(&ids, std::convert::identity, out, layout),
        }
    }

    fn translate<T: Copy + Default + Eq>(
        self,
        table: &[T],
        expand: impl Fn(T) -> u64,
        out: &mut impl Write,
        layout: &mut TripleLayout,
    ) -> io::Result<u64> {
        if table.len() != self.count || table.contains(&T::default()) {
            return Err(bad("incomplete code translation"));
        }
        let mut seen = zeroes::<u64>(self.count.div_ceil(64))?;
        let mut count = 0u64;
        for row in self.triples {
            let mut ids = [0; 3];
            for (dst, code) in ids.iter_mut().zip(row?) {
                let i = code as usize;
                *dst = expand(
                    *table
                        .get(i)
                        .ok_or_else(|| bad("triple refers to unknown source code"))?,
                );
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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn compact_and_wide_translations_charge_partial_bitmap_words_and_agree_on_every_row() {
        let count = 65;
        let mut expected = None;
        for compact in [false, true] {
            let mut triples = (0..count as u32).rev().map(|i| Ok([1, 0, i]));
            let input = Input {
                count,
                compact,
                triples: &mut triples,
            };
            let bytes = count * if compact { 4 } else { 8 } + 16;
            assert!(input.translation(bytes - 1).is_err());
            let mut table = input.translation(bytes).unwrap();
            assert!(table.assign(count as u64, TermId(1 << 60)).is_err());
            for i in 0..count as u64 {
                let tag = if i == 0 { 1 } else { 1 + i % 3 };
                let term = TermId(tag << 60 | ((1 << 29) - i - 1));
                table.assign(i, term).unwrap();
                assert!(table.assign(i, term).is_err());
            }
            let mut output = Vec::new();
            let mut layout = TripleLayout::for_terms(1 << 29);
            assert_eq!(
                input.write(table, &mut output, &mut layout).unwrap(),
                count as u64
            );
            if let Some(wide) = expected {
                assert_eq!(output, wide);
            }
            expected = Some(output);
        }
    }

    #[test]
    fn compact_translation_rejects_out_of_range_ordinals_and_incomplete_assignments() {
        let input = Input {
            count: 1,
            compact: true,
            triples: &mut std::iter::empty(),
        };
        let mut map = input.translation(12).unwrap();
        assert!(map.assign(0, TermId((1 << 60) | (1 << 29))).is_err());
        assert!(
            input
                .write(map, &mut io::sink(), &mut TripleLayout::for_terms(1))
                .is_err()
        );
    }
}
