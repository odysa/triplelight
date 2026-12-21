//! Factor *all* occurrences of selected object labels out of both matrices.
//! Each retained object owns one set per predicate over a common, local
//! subject alphabet. Every edge belongs to exactly one representation.
mod directory;
mod join;
mod joint;
mod members;
mod probe;
mod selection;

use super::image::{malformed, Decoder, Encoder};
use super::{Alphabet, Bits};
use crate::contract::{Triple, Work};
use directory::{Census, Directory};
use members::{Accumulator, Members};
use selection::Policy;
use std::collections::HashMap;
use std::io;

const MAX_ROWS: usize = 256;
type Pair = [u64; 2];

fn certificates() -> bool {
    static ROWS: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ROWS.get_or_init(|| std::env::var("TL_SUCCINCT_CERTIFICATES").as_deref() == Ok("rows"))
}

struct Row {
    key: Pair, // O,P
    bits: Members,
}

#[derive(Clone, Copy)]
pub(super) enum Layout {
    Dense,
    Signed,
    Indexed,
    Pruned,
}

pub(super) struct Terminals {
    subjects: Alphabet,
    rows: Vec<Row>,
    signed: bool,
    // If nonzero, every support ordinal below this limit is incident to
    // every row and all rows have the same predicate.
    complete_until: usize,
    // Number of extracted object labels still present as empty slots in
    // the stable residual alphabet. Derived from its map at configuration.
    gaps: usize,
    directory: Option<Directory>,
}

impl Terminals {
    fn new(subjects: Alphabet, rows: Vec<Row>, signed: bool, directory: Option<Directory>) -> Self {
        let mut complete_until = 0;
        if certificates() {
            complete_until = subjects.len();
            for row in &rows {
                if row.key[1] != rows[0].key[1] {
                    complete_until = 0;
                    break;
                }
                complete_until = complete_until.min(row.bits.complete_prefix());
                if complete_until == 0 {
                    break;
                }
            }
        }
        Self {
            subjects,
            rows,
            signed,
            complete_until,
            gaps: 0,
            directory,
        }
    }

    pub(super) fn layout(&self) -> Layout {
        match &self.directory {
            Some(d) if d.pruned() => Layout::Pruned,
            Some(_) => Layout::Indexed,
            None if self.signed => Layout::Signed,
            None => Layout::Dense,
        }
    }

    pub(super) fn bind_objects(&mut self, alphabet: &Alphabet) {
        self.gaps = self
            .rows
            .chunk_by(|x, y| x.key[0] == y.key[0])
            .filter(|group| {
                alphabet
                    .lookup(group[0].key[0], &mut Work::default())
                    .is_some()
            })
            .count();
    }

    pub(super) fn span_savings(&self) -> u128 {
        self.subjects.span_savings()
    }

    pub(super) fn gaps(&self) -> usize {
        self.gaps
    }

    pub(super) fn prepare_envelopes(&mut self, mode: &str) {
        if let Some(directory) = &mut self.directory {
            directory.configure(&self.rows, self.subjects.len(), mode);
        }
    }

    pub(super) fn shape(&self) -> [usize; 10] {
        let [bytes, exact, singles] = self.directory.as_ref().map_or([0; 3], Directory::footprint);
        let mut totals = [
            self.rows.len(),
            self.subjects.len(),
            0,
            0,
            0,
            0,
            0,
            bytes,
            exact,
            singles,
        ];
        for row in &self.rows {
            totals[2] += row.bits.ones();
            let (class, words) = row.bits.storage();
            totals[3 + class] += 1;
            totals[6] += 8 * (words + self.signed as usize);
        }
        totals
    }

    pub(super) fn factor(
        input: &[Triple],
        budget: usize,
        sorted: Option<&mut Vec<u64>>,
        chain: &str,
    ) -> (Option<Self>, Vec<u64>, Option<u128>) {
        let policy = Policy::configured();
        if let Some(mode) = joint::Mode::active(policy, chain, budget) {
            if let Some(objects) = sorted {
                return joint::build(input, objects, budget, mode);
            }
        }
        let (leaves, removed) = if budget == 0 || input.len() < 64 {
            (None, Vec::new())
        } else {
            Self::select(input, budget, sorted.as_ref().map(|o| o.as_slice()), policy)
        };
        if let Some(objects) = sorted {
            objects.dedup();
            if let Some(terms) = &leaves {
                terms.exclude_objects(objects);
            }
        }
        (leaves, removed, None)
    }

    fn select(
        input: &[Triple],
        budget: usize,
        sorted: Option<&[u64]>,
        policy: Policy,
    ) -> (Option<Self>, Vec<u64>) {
        let signed = policy.signed();
        let (keys, n) = policy.choose(input, budget, sorted);
        Self::materialize(input, keys, n, signed)
    }

    fn materialize(
        input: &[Triple],
        keys: Vec<(Pair, usize)>,
        n: usize,
        signed: bool,
    ) -> (Option<Self>, Vec<u64>) {
        if keys.is_empty() {
            return (None, Vec::new());
        }
        let ids: HashMap<_, _> = keys.iter().enumerate().map(|(i, &(k, _))| (k, i)).collect();
        let mut census = Census::start(signed, &keys, n);
        let mut support = Vec::with_capacity(n);
        let mut masks: Vec<_> = keys
            .iter()
            .map(|&(_, degree)| Accumulator::new(n, degree, signed))
            .collect();
        let mut removed = vec![0; input.len().div_ceil(64)];
        for (i, &[s, p, o]) in input.iter().enumerate() {
            let Some(&j) = ids.get(&[o, p]) else {
                continue;
            };
            removed[i / 64] |= 1 << (i % 64);
            if i > 0 && input[i] == input[i - 1] {
                continue;
            }
            if support.last() != Some(&s) {
                support.push(s);
            }
            masks[j].push(support.len() - 1);
            if let Some(c) = &mut census {
                c.add(support.len() - 1, j);
            }
        }
        assert_eq!(support.len(), n);
        let subjects = Alphabet::sorted(support).compact();
        let rows = keys
            .into_iter()
            .zip(masks)
            .map(|((key, degree), mask)| {
                let bits = mask.finish();
                debug_assert_eq!(bits.ones(), degree);
                Row { key, bits }
            })
            .collect();
        (
            Some(Self::new(
                subjects,
                rows,
                signed,
                census.and_then(Census::finish),
            )),
            removed,
        )
    }

    /// The extraction unit is an entire O label. Project the remaining
    /// alphabet by merging sorted keys, with no second object sort.
    pub(super) fn exclude_objects(&self, ids: &mut Vec<u64>) {
        let mut rows = self.rows.as_slice();
        ids.retain(|&id| {
            while rows.first().is_some_and(|row| row.key[0] < id) {
                rows = &rows[1..];
            }
            rows.first().is_none_or(|row| row.key[0] != id)
        });
    }

    fn row_bytes(&self) -> u64 {
        16 + 8 * self.signed as u64
    }

    fn at(&self, k: Pair, w: &mut Work) -> usize {
        self.rows.partition_point(|r| {
            w.read_bytes += 16;
            r.key < k
        })
    }

    fn lookup(&self, key: Pair, w: &mut Work) -> Option<&Members> {
        let i = self.at(key, w);
        let row = self.rows.get(i)?;
        w.read_bytes += self.row_bytes();
        (row.key == key).then_some(&row.bits)
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.rows.len() as u64, self.subjects.len() as u64])?;
        self.subjects.encode(out)?;
        for r in &self.rows {
            out.payload(&r.key)?;
            r.bits.encode(out, self.signed)?;
        }
        if let Some(directory) = &self.directory {
            directory.encode(out)?;
        }
        Ok(())
    }

    pub(super) fn decode(input: &mut Decoder, limit: usize, layout: Layout) -> io::Result<Self> {
        let signed = !matches!(layout, Layout::Dense);
        let k = input.number()?;
        let n = input.number()?;
        let rows_limit = if signed {
            selection::SIGNED_ROWS
        } else {
            MAX_ROWS
        };
        let support_limit = if signed {
            isize::MAX as usize / 24
        } else {
            limit
        };
        if k == 0
            || k > rows_limit
            || n == 0
            || (!signed && n > support_limit / k)
            || n > support_limit
            || n.checked_mul(k).is_none()
        {
            return Err(malformed());
        }
        let subjects = Alphabet::decode(input, n)?;
        if subjects.len() != n {
            return Err(malformed());
        }
        let mut rows: Vec<Row> = Vec::with_capacity(k);
        for _ in 0..k {
            let key = [input.word()?, input.word()?];
            let bits = Members::decode(input, n, signed)?;
            if bits.ones() == 0 || rows.last().is_some_and(|r| r.key >= key) {
                return Err(malformed());
            }
            rows.push(Row { key, bits });
        }
        let directory = match layout {
            Layout::Dense | Layout::Signed => None,
            Layout::Indexed => Some(Directory::decode(input, &rows, n)?),
            Layout::Pruned => Some(Directory::reconstruct(input, &rows, n)?),
        };
        Ok(Self::new(subjects, rows, signed, directory))
    }
}

#[cfg(test)]
mod tests {
    use super::super::Relation;
    use super::*;
    use crate::contract::{Index, ORDERS};

    #[test]
    fn signed_roundtrip_with_full_partial_and_sparse_slices() {
        let mut input = Vec::new();
        for s in 0..2048 {
            input.push([s, 1, 0]);
            if s % 257 != 0 {
                input.push([s, 2, 1]);
            }
            if s % 24 == 0 {
                input.extend([[s, 2, 2]; 2]);
            }
            if s % 2 == 1 {
                input.push([s, 2, 3]);
            }
            input.push([s, 3, 9 + s]);
        }
        let unique: Vec<_> = super::super::distinct(&input, &[]).collect();
        for policy in [Policy::Signed, Policy::Priced] {
            let (leaves, excluded) = Terminals::select(&input, 64, None, policy);
            let cold: Vec<_> = super::super::distinct(&input, &excluded).collect();
            let mut index = Relation::construct(&cold, 0);
            index.terminals = leaves;
            let mut bytes = Vec::new();
            index.write(&mut bytes).unwrap();
            assert_eq!(&bytes[..8], b"TLSUCC05");
            let index = Relation::open(&bytes).unwrap();
            let mut copy = Vec::new();
            index.write(&mut copy).unwrap();
            assert_eq!(bytes, copy);
            for order in ORDERS {
                let mut expected = unique.clone();
                expected.sort_unstable_by_key(|r| order.map(|j| r[j]));
                let mut got = Vec::new();
                index.visit(order, &[], 0, None, &mut Work::default(), &mut |row| {
                    got.push(row);
                    true
                });
                assert_eq!(expected, got);
            }
        }
    }
}
