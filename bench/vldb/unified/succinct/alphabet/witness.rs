//! Reuse facts observed by an ordinary role lookup. No warming pass.
//! A payload word certifies both directions on a consecutive rank range.
use super::{packed, Alphabet, Bits, Work};

const SETS: usize = 256;
const WAYS: usize = 4;
type Set = [Word; WAYS];

#[derive(Clone, Copy, Default)]
struct Word {
    // All set bits from one physical select payload.
    mask: u64,
    block: u32,
    first: u32,
}

impl Word {
    fn witness(bits: &Bits, i: usize, w: &mut Work) -> (usize, Self) {
        let (hit, mask) = bits.selected(true, i, w);
        let prior = (mask & ((1u64 << (hit % 64)) - 1)).count_ones() as usize;
        let word = match (u32::try_from(hit / 64), u32::try_from(i - prior)) {
            (Ok(block), Ok(first)) => Self { mask, block, first },
            _ => Self::default(),
        };
        (hit, word)
    }
    fn count(self) -> usize {
        self.mask.count_ones() as usize
    }

    fn covers(self, i: usize) -> bool {
        i.wrapping_sub(self.first as usize) < self.count()
    }

    fn select(self, i: usize) -> usize {
        debug_assert!(self.covers(i));
        let mut bits = self.mask;
        for _ in self.first as usize..i {
            bits &= bits - 1;
        }
        self.block as usize * 64 + bits.trailing_zeros() as usize
    }

    /// If i is covered, the block containing its last rank is either
    /// i/64 or i/64+1. No duplication at logical rank boundaries.
    fn bucket(self) -> usize {
        ((self.first as usize + self.count() - 1) / 64) % SETS
    }
}

#[derive(Default)]
struct Last {
    word: Word,
    gap: std::ops::Range<usize>,
    omitted: usize,
}

#[derive(Default, Debug, PartialEq, Eq, Copy, Clone)]
enum Reuse {
    #[default]
    Off,
    Last,
    Held,
    Table,
}

#[derive(Default)]
pub(in super::super) struct Roles {
    reuse: Reuse,
    last: [Last; 3],
    objects: Vec<Set>,
    stats: [u64; 12],
}

impl Roles {
    pub(in super::super) fn configured() -> Self {
        std::env::var("TL_SUCCINCT_ROLE")
            .ok()
            .as_deref()
            .and_then(Self::named)
            .unwrap_or_default()
    }
    pub(in super::super) fn named(s: &str) -> Option<Self> {
        let reuse = match s {
            "off" => Reuse::Off,
            "last" => Reuse::Last,
            "held" => Reuse::Held,
            "table" => Reuse::Table,
            _ => return None,
        };
        Some(Self {
            reuse,
            ..Self::default()
        })
    }

    pub(in super::super) fn reserve(&mut self, slots: usize, w: &mut Work) -> usize {
        let bytes = SETS * std::mem::size_of::<Set>();
        if matches!(self.reuse, Reuse::Held | Reuse::Table) && slots >= bytes / 4 {
            self.objects = vec![[Word::default(); WAYS]; SETS];
            self.stats[0] = bytes as u64;
            w.buffered += (SETS * WAYS) as u64;
            slots - bytes / 4
        } else {
            slots
        }
    }

    pub(in super::super) fn heap(&self) -> u64 {
        self.stats[0]
    }
    #[cfg(any(test, feature = "frontier_trace"))]
    pub(in super::super) fn receipt(&self) -> [u64; 12] {
        self.stats
    }

    fn high(&mut self, role: usize, bits: &Bits, i: usize, w: &mut Work) -> usize {
        let cache = role == 2 && self.reuse == Reuse::Table && !self.objects.is_empty();
        let current = self.last[role].word;
        if current.covers(i) {
            self.stats[4 + role] += 1;
            return current.select(i);
        }
        if cache {
            for bucket in [i / 64, i / 64 + 1] {
                for &candidate in &self.objects[bucket % SETS] {
                    if candidate.covers(i) {
                        self.stats[7] += 1;
                        self.last[role].word = candidate;
                        return candidate.select(i);
                    }
                }
            }
        }
        let (hit, word) = Word::witness(bits, i, w);
        self.last[role].word = word;
        if cache && word.mask != 0 {
            let set = &mut self.objects[word.bucket()];
            self.stats[8] += 1;
            self.stats[9] += u64::from(set[WAYS - 1].mask != 0);
            set.rotate_right(1);
            set[0] = word;
            w.buffered += WAYS as u64;
        }
        hit
    }

    pub(in super::super) fn get(
        &mut self,
        role: usize,
        a: &Alphabet,
        i: usize,
        w: &mut Work,
    ) -> u64 {
        if self.reuse == Reuse::Off {
            return a.get(i, w);
        }
        self.stats[1 + role] += 1;
        let entry = w.read_bytes;
        let value = match a {
            Alphabet::Bitmap { base, bits } => *base + self.high(role, bits, i, w) as u64,
            Alphabet::EliasFano {
                base,
                width,
                high,
                low,
            } => {
                let upper = (self.high(role, high, i, w) - i) as u64;
                let start = w.read_bytes;
                let lower = packed(low, width * i, *width, w);
                self.stats[10] += w.read_bytes - start;
                *base + ((upper << width) | lower)
            }
            Alphabet::Holes { base, len, before } => {
                let last = &mut self.last[role];
                if last.gap.contains(&i) {
                    self.stats[4 + role] += 1;
                } else {
                    // Each tested inequality holds for the entire
                    // interval, even with duplicate omission ranks.
                    let mut range = 0..*len;
                    last.omitted = before.partition_point(|&h| {
                        w.read_bytes += 8;
                        if h <= i as u64 {
                            range.start = range.start.max(h as usize);
                            true
                        } else {
                            range.end = range.end.min(h as usize);
                            false
                        }
                    });
                    last.gap = range;
                }
                *base + (i + last.omitted) as u64
            }
            _ => a.get(i, w),
        };
        self.stats[11] += w.read_bytes - entry;
        value
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn verify(values: Vec<u64>) -> [u64; 12] {
        // A span cut may replace the omitted-rank map with a dense
        // progression and a remap. Test the configured representation
        // for value and cost equivalence. Measure witness reuse on the
        // uncut representation whose encoding the assertions refer to.
        check_layout(&values, Alphabet::sorted(values.clone()).compact());
        check_layout(&values, Alphabet::sorted(values.clone()).compress(false))
    }

    fn check_layout(values: &[u64], a: Alphabet) -> [u64; 12] {
        let n = values.len();
        let mut last = Roles::named("last").unwrap();
        let mut table = Roles::named("table").unwrap();
        let mut w = Work::default();
        assert_eq!(table.reserve(4096, &mut w), 0);
        assert_eq!(table.heap(), 16 << 10);
        let mut seed = 0xd5d510003713aac0u64;
        for role in 0..3 {
            for i in (0..n).chain((0..n).rev()).chain((0..2 * n).map(|_| {
                seed ^= seed << 13;
                seed ^= seed >> 7;
                seed ^= seed << 17;
                seed as usize % n
            })) {
                let mut plain = Work::default();
                assert_eq!(a.get(i, &mut plain), values[i]);
                let mut prior = Work::default();
                assert_eq!(last.get(role, &a, i, &mut prior), values[i]);
                let mut paid = Work::default();
                assert_eq!(table.get(role, &a, i, &mut paid), values[i]);
                assert!(
                    paid.read_bytes <= prior.read_bytes && prior.read_bytes <= plain.read_bytes
                );
            }
        }
        let trace = table.receipt();
        assert_eq!(&last.receipt()[4..7], &trace[4..7]);
        trace
    }

    #[test]
    fn adjacent_omissions_empty_ranks_and_full_u64_maps() {
        verify(vec![0, 9, u64::MAX]);
        verify((0..1024).map(|x| x * 5).collect());
        let holes = verify((0..2050).filter(|&i| !(896..920).contains(&i)).collect());
        assert!(holes[4] > 0 && holes[8] == 0);
        let bitmap = verify(
            (0u64..200_000)
                .filter(|i| i % 7 == 1 || i % 7 == 0)
                .collect(),
        );
        assert!(bitmap[7] > 0 && bitmap[9] > 0);
        let sparse = verify(
            (0u64..14_001)
                .map(|i| {
                    if i == 14_000 {
                        u64::MAX
                    } else {
                        710_091 * i + i % 3
                    }
                })
                .collect(),
        );
        assert!(sparse[7] > 0 && sparse[10] > 0);
    }

    #[test]
    fn activated_rank_is_a_witness_even_across_bucket_wraparound() {
        for start in [0, 1, 31, 62, 63, 64, 65, 16369, 16383, u32::MAX - 64] {
            for mask in [
                1,
                1 << 63,
                0x0010_00f8_030b,
                0x85d0_ea71_e073_9911,
                u64::MAX,
            ] {
                let word = Word {
                    first: start,
                    block: 246,
                    mask,
                };
                for i in 0..word.count() {
                    let j = start as usize + i;
                    assert!(word.covers(j));
                    let at = word.select(j);
                    assert_eq!(at / 64, 246);
                    assert_ne!(mask & (1 << (at % 64)), 0);
                    assert_eq!((mask & ((1 << (at % 64)) - 1)).count_ones() as usize, i);
                    assert!([j / 64 % SETS, (j / 64 + 1) % SETS].contains(&word.bucket()));
                }
                assert!(!word.covers(start as usize + word.count()));
            }
        }
    }

    #[test]
    fn table_and_held_deny_without_allocating_below_exact_boundary() {
        for mode in ["table", "held"] {
            for words in [0, 4095, 4096, 4097] {
                let mut reuse = Roles::named(mode).unwrap();
                let mut w = Work::default();
                let remaining = reuse.reserve(words, &mut w);
                let heap = reuse.heap() as usize;
                assert_eq!(remaining + heap / 4, words);
                assert_eq!(heap != 0, words >= 4096);
                assert_eq!(w.buffered, if words >= 4096 { 1024 } else { 0 });
            }
        }
    }
}
