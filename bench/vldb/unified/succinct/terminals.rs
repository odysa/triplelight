//! Factor *all* occurrences of selected object labels out of both matrices.
//! Each retained object owns one mask per predicate over a common, local
//! subject alphabet. Every edge belongs to exactly one representation.
mod join;
mod probe;

use super::image::{malformed, Decoder, Encoder};
use super::{distinct, Alphabet, Bits};
use crate::contract::{Triple, Work};
use std::collections::{BTreeSet, HashMap};
use std::io;

const CANDIDATES: usize = 4096;
const MAX_ROWS: usize = 256;
type Pair = [u64; 2];

struct Row {
    key: Pair, // O,P
    bits: Bits,
}

pub(super) struct Terminals {
    subjects: Alphabet,
    rows: Vec<Row>,
}

/// Misra–Gries nominates a bounded set. Recount survivors exactly and
/// include only frequencies strictly above the guaranteed threshold.
fn frequent(input: &[Triple], budget: usize) -> (usize, Vec<u64>) {
    let mut counts = HashMap::with_capacity(CANDIDATES);
    let mut n = 0;
    for [_, _, o] in distinct(input, &[]) {
        n += 1;
        if let Some(c) = counts.get_mut(&o) {
            *c += 1;
        } else if counts.len() < CANDIDATES {
            counts.insert(o, 1usize);
        } else {
            counts.retain(|_, v| {
                *v -= 1;
                *v > 0
            });
        }
    }
    for c in counts.values_mut() {
        *c = 0;
    }
    for [_, _, o] in distinct(input, &[]) {
        if let Some(c) = counts.get_mut(&o) {
            *c += 1;
        }
    }
    let floor = (n / (CANDIDATES + 1) + 1).max(64);
    let mut ranked: Vec<_> = counts.into_iter().filter(|&(_, c)| c >= floor).collect();
    ranked.sort_unstable_by_key(|&(o, c)| (std::cmp::Reverse(c), o));
    (n, ranked.into_iter().take(budget).map(|x| x.0).collect())
}

/// For a ranked object prefix of length j, a subject participates iff
/// the minimum rank among its incident objects is below j. This prices
/// every prefix in a single SPO pass, without building tentative masks.
fn choose(input: &[Triple], budget: usize) -> Vec<Pair> {
    let (n, labels) = frequent(input, budget);
    if labels.is_empty() {
        return Vec::new();
    }
    let ranked: HashMap<_, _> = labels.iter().enumerate().map(|(i, &o)| (o, i)).collect();
    let mut predicates = vec![BTreeSet::new(); labels.len()];
    let mut first = vec![0; labels.len() + 1];
    for group in input.chunk_by(|x, y| x[0] == y[0]) {
        let mut rank = labels.len();
        for &[_, p, o] in group {
            if let Some(&j) = ranked.get(&o) {
                rank = rank.min(j);
                if predicates[j].len() <= budget {
                    predicates[j].insert(p);
                }
            }
        }
        first[rank] += 1usize;
    }
    let mut keys = Vec::new();
    let mut union = 0;
    for (j, &o) in labels.iter().enumerate() {
        union += first[j];
        let rows = keys.len() + predicates[j].len();
        // Limit the rounded raw mask payload to one byte per input edge.
        // Directories, keys and alphabet are charged in addition to this.
        if rows > budget || rows.saturating_mul(8 * union.div_ceil(64)) > n {
            break;
        }
        keys.extend(predicates[j].iter().map(|&p| [o, p]));
    }
    keys.sort_unstable();
    keys
}

impl Terminals {
    pub(super) fn shape(&self) -> [usize; 3] {
        [
            self.rows.len(),
            self.subjects.len(),
            self.rows.iter().map(|row| row.bits.ones()).sum(),
        ]
    }

    pub(super) fn factor(input: &[Triple], budget: usize) -> (Option<Self>, Vec<u64>) {
        if budget == 0 || input.len() < 64 {
            return (None, Vec::new());
        }
        let keys = choose(input, budget.min(MAX_ROWS));
        if keys.is_empty() {
            return (None, Vec::new());
        }
        let ids: HashMap<_, _> = keys.iter().enumerate().map(|(i, &k)| (k, i)).collect();
        let mut support = Vec::new();
        let mut masks = vec![Vec::new(); keys.len()];
        let mut removed = vec![0; input.len().div_ceil(64)];
        for (i, &[s, p, o]) in input.iter().enumerate() {
            let Some(&j) = ids.get(&[o, p]) else {
                continue;
            };
            if support.last() != Some(&s) {
                if support.len().is_multiple_of(64) {
                    for v in &mut masks {
                        v.push(0u64);
                    }
                }
                support.push(s);
            }
            *masks[j].last_mut().unwrap() |= 1 << ((support.len() - 1) % 64);
            removed[i / 64] |= 1 << (i % 64);
        }
        let subjects = Alphabet::sorted(support).compact();
        let rows = keys
            .into_iter()
            .zip(masks)
            .map(|(key, mut words)| {
                words.shrink_to_fit();
                Row {
                    key,
                    bits: Bits::from_words(subjects.len(), words),
                }
            })
            .collect();
        (Some(Self { subjects, rows }), removed)
    }

    fn at(&self, k: Pair, w: &mut Work) -> usize {
        self.rows.partition_point(|r| {
            w.read_bytes += 16;
            r.key < k
        })
    }

    fn lookup(&self, key: Pair, w: &mut Work) -> Option<&Bits> {
        let i = self.at(key, w);
        let row = self.rows.get(i)?;
        w.read_bytes += 16;
        (row.key == key).then_some(&row.bits)
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.rows.len() as u64, self.subjects.len() as u64])?;
        self.subjects.encode(out)?;
        for r in &self.rows {
            out.payload(&r.key)?;
            r.bits.encode(out)?;
        }
        Ok(())
    }

    pub(super) fn decode(input: &mut Decoder, limit: usize) -> io::Result<Self> {
        let k = input.number()?;
        let n = input.number()?;
        if k == 0 || k > MAX_ROWS || n == 0 || n > limit / k {
            return Err(malformed());
        }
        let subjects = Alphabet::decode(input, n)?;
        if subjects.len() != n {
            return Err(malformed());
        }
        let mut rows: Vec<Row> = Vec::with_capacity(k);
        for _ in 0..k {
            let key = [input.word()?, input.word()?];
            let bits = Bits::decode(input, n)?;
            if bits.ones() == 0 || rows.last().is_some_and(|r| r.key >= key) {
                return Err(malformed());
            }
            rows.push(Row { key, bits });
        }
        Ok(Self { subjects, rows })
    }
}
