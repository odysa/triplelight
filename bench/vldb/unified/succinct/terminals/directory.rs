//! One byte per active subject. Decode to the exact selected degree plus
//! a cover of its object rows. Every candidate is still verified in place.
mod envelope;
mod planner;
mod pruned;

use super::{malformed, Decoder, Encoder, Pair, Row};
use crate::contract::Work;
use std::io;
use std::ops::Range;

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Debug)]
struct Profile {
    degree: u16,
    cover: u16,
}

impl Profile {
    fn add(&mut self, position: usize, k: usize) {
        self.degree += 1;
        self.cover |= 1 << (position * 16 / k);
    }
}

/// A mask always names the finest 16 bins, regardless of code resolution.
fn expand(bits: u16, level: usize) -> u16 {
    let stride = 16 >> level;
    let lane = u16::MAX >> (16 - stride);
    let mut mask = 0;
    let mut bits = bits;
    while bits != 0 {
        mask |= lane << (bits.trailing_zeros() as usize * stride);
        bits &= bits - 1;
    }
    mask
}

fn coarsen(mask: u16, level: usize) -> u16 {
    let stride = 16 >> level;
    let mut bits = 0;
    let mut mask = mask;
    while mask != 0 {
        bits |= 1 << (mask.trailing_zeros() as usize / stride);
        mask &= mask - 1;
    }
    expand(bits, level)
}

/// Coalesce neighboring bins. Rounding endpoints upwards exactly inverts
/// floor(16 * row / K), even when K is not divisible by the bin count.
pub(super) fn candidates(mut mask: u16, k: usize) -> impl Iterator<Item = Range<usize>> {
    std::iter::from_fn(move || {
        if mask == 0 {
            return None;
        }
        let first = mask.trailing_zeros();
        let width = (mask >> first).trailing_ones();
        mask &= !((u16::MAX >> (16 - width)) << first);
        Some((first as usize * k).div_ceil(16)..((first + width) as usize * k).div_ceil(16))
    })
}

#[derive(Clone, Copy)]
enum Policy {
    Degree,
    Uniform,
    Adaptive,
    Pruned,
}

pub(super) struct Census {
    policy: Policy,
    profiles: Vec<Profile>,
    rows: usize,
}

impl Census {
    pub(super) fn start(signed: bool, keys: &[(Pair, usize)], subjects: usize) -> Option<Self> {
        let policy = match std::env::var("TL_SUCCINCT_DIRECTORY").as_deref() {
            Ok("degree") => Policy::Degree,
            Ok("uniform") => Policy::Uniform,
            Ok("adaptive") => Policy::Adaptive,
            Ok("pruned") => Policy::Pruned,
            _ => return None,
        };
        if !signed || keys.len() < 4 || keys.iter().any(|k| k.0[1] != keys[0].0[1]) {
            return None;
        }
        Some(Self {
            policy,
            profiles: vec![Profile::default(); subjects],
            rows: keys.len(),
        })
    }

    pub(super) fn add(&mut self, subject: usize, row: usize) {
        self.profiles[subject].add(row, self.rows);
    }

    pub(super) fn finish(self) -> Option<Directory> {
        if matches!(self.policy, Policy::Pruned) {
            return pruned::build(self.profiles, self.rows);
        }
        let classes = planner::decide(&self.profiles, self.rows, self.policy)?;
        let table = decode_table(&classes, self.rows).expect("valid directory plan");
        let mut index = vec![(0usize, 0usize, 0usize); self.rows + 1];
        let mut start = 0;
        for &(degree, level) in &classes {
            let end = start + planner::states(degree, level);
            index[degree] = (start, end, level);
            start = end;
        }
        let mut codes = vec![0u64; self.profiles.len().div_ceil(8)];
        for (s, profile) in self.profiles.into_iter().enumerate() {
            let (start, end, level) = index[profile.degree as usize];
            let target = coarsen(profile.cover, level);
            let i = table[start..end]
                .binary_search_by_key(&target, |v| v.cover)
                .unwrap();
            codes[s / 8] |= ((i + start) as u64) << ((s % 8) * 8);
        }
        Some(Directory {
            classes,
            table,
            codes,
            envelopes: None,
        })
    }
}

pub(super) struct Directory {
    classes: Vec<(usize, usize)>,
    table: Box<[Profile]>,
    codes: Vec<u64>,
    envelopes: Option<Box<envelope::Envelopes>>,
}

fn decode_table(classes: &[(usize, usize)], k: usize) -> io::Result<Box<[Profile]>> {
    let mut table = Vec::new();
    let mut previous = 0;
    for &(d, level) in classes {
        if d <= previous
            || d > k
            || level > planner::max_level(k)
            || table.len() + planner::states(d, level) > 256
        {
            return Err(malformed());
        }
        previous = d;
        for bits in 1u32..(1 << (1 << level)) {
            if bits.count_ones() as usize <= d {
                table.push(Profile {
                    degree: d as u16,
                    cover: expand(bits as u16, level),
                });
            }
        }
    }
    Ok(table.into_boxed_slice())
}

impl Directory {
    pub(super) fn configure(&mut self, rows: &[Row], n: usize, mode: &str) {
        if self.pruned() {
            self.envelopes = envelope::Envelopes::build(self, rows, n, mode);
        }
    }

    pub(super) fn footprint(&self) -> [usize; 3] {
        self.envelopes.as_ref().map_or([0; 3], |e| e.footprint())
    }

    pub(super) fn common(&self, s: usize, t: usize, rows: &[Row], w: &mut Work) -> Option<u64> {
        let envelope = self.envelopes.as_ref()?;
        w.read_bytes += 16;
        envelope.common([self.code(s), self.code(t)], [s, t], rows, w)
    }

    fn code(&self, s: usize) -> usize {
        (self.codes[s / 8] >> ((s % 8) * 8) & 255) as usize
    }

    pub(super) fn get(&self, s: usize, w: &mut Work) -> (usize, u16) {
        // One packed code word and one 4-byte entry in the derived table.
        w.read_bytes += 12;
        let profile = self.table[self.code(s)];
        (profile.degree as usize, profile.cover)
    }

    pub(super) fn pruned(&self) -> bool {
        self.classes.is_empty()
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        if self.pruned() {
            return out.directory(&self.codes);
        }
        out.header(&[self.classes.len() as u64])?;
        for chunk in self.classes.chunks(4) {
            let mut value = 0;
            for (i, &(d, level)) in chunk.iter().enumerate() {
                let descriptor = ((d - 1) << 4) | level;
                value |= (descriptor as u64) << (16 * i);
            }
            out.directory(&[value])?;
        }
        out.directory(&self.codes)
    }

    /// A byte partition and the unique membership payload determine the
    /// degree and exact occupied-bin union of every observed code.
    pub(super) fn reconstruct(input: &mut Decoder, rows: &[Row], n: usize) -> io::Result<Self> {
        let k = rows.len();
        if k < 4 || rows.iter().any(|r| r.key[1] != rows[0].key[1]) {
            return Err(malformed());
        }
        let codes = input.words(n.div_ceil(8))?;
        if !n.is_multiple_of(8) && codes[n / 8] >> ((n % 8) * 8) != 0 {
            return Err(malformed());
        }
        let mut profiles = vec![Profile::default(); n];
        for (j, row) in rows.iter().enumerate() {
            row.bits.recover(|s| profiles[s].add(j, k));
        }
        let mut table = [Profile::default(); 256];
        let mut size = 0;
        let level = planner::max_level(k);
        for (s, p) in profiles.into_iter().enumerate() {
            let code = (codes[s / 8] >> (8 * (s % 8)) & 255) as usize;
            let entry = &mut table[code];
            if p.degree == 0 || (entry.degree != 0 && entry.degree != p.degree) {
                return Err(malformed());
            }
            entry.degree = p.degree;
            entry.cover |= coarsen(p.cover, level);
            size = size.max(code + 1);
        }
        if table[..size].iter().any(|entry| entry.degree == 0) {
            return Err(malformed());
        }
        Ok(Self {
            classes: Vec::new(),
            table: table[..size].into(),
            codes,
            envelopes: None,
        })
    }

    pub(super) fn decode(input: &mut Decoder, rows: &[Row], n: usize) -> io::Result<Self> {
        let k = rows.len();
        let count = input.number()?;
        if !(1..=256).contains(&count) || k < 4 || rows.iter().any(|r| r.key[1] != rows[0].key[1]) {
            return Err(malformed());
        }
        let mut classes = Vec::with_capacity(count);
        let mut word = 0;
        for i in 0..count {
            if i % 4 == 0 {
                word = input.word()?;
            }
            let value = (word & 65535) as usize;
            classes.push((1 + value / 16, value % 16));
            word >>= 16;
        }
        if word != 0 {
            return Err(malformed());
        }
        let table = decode_table(&classes, k)?;
        let codes = input.words(n.div_ceil(8))?;
        if !n.is_multiple_of(8) && codes[n / 8] >> ((n % 8) * 8) != 0 {
            return Err(malformed());
        }
        let directory = Self {
            classes,
            table,
            codes,
            envelopes: None,
        };
        directory.verify(rows, n)?;
        Ok(directory)
    }

    /// A directory is a proof, so validate it against the canonical rows
    /// on open. This temporary degree counter and the traversal are charged
    /// to opening, including the case of a mostly full negative row.
    fn verify(&self, rows: &[Row], n: usize) -> io::Result<()> {
        let mut remaining = Vec::with_capacity(n);
        for s in 0..n {
            let entry = self.table.get(self.code(s)).ok_or_else(malformed)?;
            remaining.push(entry.degree);
        }
        let mut w = Work::default();
        for (j, row) in rows.iter().enumerate() {
            let lane = 1 << (j * 16 / rows.len());
            let mut next = 0;
            while let Some(s) = row.bits.next_one(next, &mut w) {
                if self.table[self.code(s)].cover & lane == 0 || remaining[s] == 0 {
                    return Err(malformed());
                }
                remaining[s] -= 1;
                next = s + 1;
            }
        }
        if remaining.iter().any(|&d| d != 0) {
            return Err(malformed());
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::Relation;
    use super::*;
    use crate::contract::{Index, Work};

    #[test]
    fn normalized_masks_invert_uneven_bucket_boundaries() {
        for k in [4, 15, 16, 17, 67] {
            for mask in 0..=u16::MAX {
                let mut got = candidates(mask, k).flatten();
                for j in 0..k {
                    if mask >> (j * 16 / k) & 1 == 1 {
                        assert_eq!(got.next(), Some(j));
                    }
                }
                assert_eq!(got.next(), None);
            }
        }
    }

    #[test]
    fn dynamic_program_matches_every_feasible_small_allocation() {
        let k = 67;
        let profiles: Vec<_> = (0..121)
            .map(|s| {
                let mut value = Profile::default();
                for i in 0..(1 + s % 5) {
                    value.add((s * 13 + i * 3) % k, k);
                }
                value
            })
            .collect();
        let score = |plan: &[(usize, usize)]| {
            profiles
                .iter()
                .map(|profile| {
                    let level = plan[profile.degree as usize - 1].1;
                    candidates(coarsen(profile.cover, level), k)
                        .map(|r| r.len())
                        .sum::<usize>()
                })
                .sum::<usize>()
        };
        let plan = planner::decide(&profiles, k, Policy::Adaptive).unwrap();
        let optimum = (0..5usize.pow(5))
            .filter_map(|mut code| {
                let levels: Vec<_> = (1..=5)
                    .map(|degree| {
                        let level = code % 5;
                        code /= 5;
                        (degree, level)
                    })
                    .collect();
                let cost = levels
                    .iter()
                    .map(|&(d, l)| planner::states(d, l))
                    .sum::<usize>();
                (cost <= 256).then(|| score(&levels))
            })
            .min()
            .unwrap();
        assert_eq!(score(&plan), optimum);
        let too_many: Vec<_> = (1..=257)
            .map(|d| Profile {
                degree: d,
                cover: 1,
            })
            .collect();
        assert!(planner::decide(&too_many, 512, Policy::Adaptive).is_none());
    }

    #[test]
    fn directories_preserve_forward_counts_and_intersections_with_residuals() {
        let mut input = Vec::new();
        for s in 0..393 {
            for o in 0..67 {
                if (s * 13 + o * 5) % 17 <= 3 + (s % 6) {
                    input.extend([[s, 5, o]; 2]);
                }
            }
            input.push([s, 5, 100 + s % 97]);
            input.push([s, 8, 1000 + s]);
        }
        let mut relation = Relation::construct(&input, 64);
        let leaves = relation.terminals.as_mut().unwrap();
        let mut profiles = vec![Profile::default(); leaves.subjects.len()];
        let k = leaves.rows.len();
        assert!(k >= 32);
        for (j, row) in leaves.rows.iter().enumerate() {
            for (s, profile) in profiles.iter_mut().enumerate() {
                if row.bits.test(s, &mut Work::default()) {
                    profile.add(j, k);
                }
            }
        }
        leaves.signed = true;
        input.dedup();
        let subject = |s, p| {
            input
                .iter()
                .filter(|t| t[0] == s && t[1] == p)
                .map(|t| t[2])
                .collect::<std::collections::BTreeSet<_>>()
        };
        for policy in [
            Policy::Degree,
            Policy::Uniform,
            Policy::Adaptive,
            Policy::Pruned,
        ] {
            let directory = Census {
                policy,
                profiles: profiles.clone(),
                rows: k,
            }
            .finish()
            .unwrap();
            relation.terminals.as_mut().unwrap().directory = Some(directory);
            let mut image = Vec::new();
            relation.write(&mut image).unwrap();
            assert_eq!(
                &image[..8],
                if matches!(policy, Policy::Pruned) {
                    b"TLSUCC07"
                } else {
                    b"TLSUCC06"
                }
            );
            let restored = Relation::open(&image).unwrap();
            let mut again = Vec::new();
            restored.write(&mut again).unwrap();
            assert_eq!(image, again);
            for (s, t) in [(0, 0), (0, 97), (4, 7), (392, 390), (33, 340), (0, 999)] {
                for p in [5, 8, 33] {
                    let a = ([0, 1, 2], [s, 5]);
                    let b = ([1, 0, 2], [p, t]);
                    let mut work = Work::default();
                    let left = subject(s, 5);
                    let right = subject(t, p);
                    let expected: Vec<_> = left.intersection(&right).copied().collect();
                    assert_eq!(restored.count(b.0, &b.1, &mut work), right.len() as u64);
                    assert_eq!(
                        restored.intersect_count(a, b, &mut work),
                        expected.len() as u64
                    );
                    assert_eq!(work.decoded, 0);
                    let mut observed = Vec::new();
                    restored.intersect(a, b, &mut work, &mut |value| {
                        observed.push(value);
                        true
                    });
                    assert_eq!(observed, expected);
                }
            }
        }
    }
}
