//! Optional Poppy-style rank directories on unsigned source support.
//! Only SP delimiter samples and selected predicate layers may change.
//! The object decoder keeps its independent prefix pricing assumptions.
use super::{inspect, malformed, width, Bits, Decoder, Encoder, Matrix, Work, FIELD, WORDS};
use std::io;

const LANES: usize = 4;
pub(super) const STEP: usize = super::STEP * LANES;
const GROUP: usize = LANES * WORDS;

fn lane_count(sample: u64, lane: usize) -> usize {
    ((sample >> (FIELD * lane)) & 1023) as usize
}

/// Each preceding complete 512-bit region contributes its local count.
/// The rank always points to real bits even in a partially padded tail.
pub(super) fn local_word(sample: u64, one: bool, index: &mut usize) -> usize {
    for lane in 0..LANES - 1 {
        let count = lane_count(sample, lane);
        let n = if one { count } else { super::STEP - count };
        if *index < n {
            return lane * WORDS;
        }
        *index -= n;
    }
    (LANES - 1) * WORDS
}

impl Bits {
    pub(super) fn sparse_prefix(&self, word: usize, w: &mut Work) -> usize {
        let sample = inspect(&self.samples, word / GROUP, w);
        let mut count = (sample >> 32) as usize;
        for lane in 0..word % GROUP / WORDS {
            count += lane_count(sample, lane);
        }
        for j in word / WORDS * WORDS..word {
            count += inspect(&self.words, j, w).count_ones() as usize;
        }
        count
    }

    /// Read old prefix populations before overwriting already-consumed
    /// slots. The backing allocation stays within the original build cap.
    fn sparsify(&mut self) {
        debug_assert!(!self.sparse && self.n <= u32::MAX as usize);
        let count = self.n.div_ceil(STEP);
        for j in 0..count {
            let start = LANES * j;
            let mut previous = self.samples[start] >> 32;
            let mut sample = previous << 32;
            for lane in 0..LANES - 1 {
                let end = self
                    .samples
                    .get(start + lane + 1)
                    .map_or(self.ones as u64, |v| v >> 32);
                sample |= (end - previous) << (FIELD * lane);
                previous = end;
            }
            self.samples[j] = sample;
        }
        self.samples.truncate(count);
        self.sparse = true;
    }

    /// Validate against the payload directly. Opening never allocates
    /// the ordinary dense sample array or a second copy of this vector.
    fn read_sparse(reader: &mut Decoder, n: usize) -> io::Result<Self> {
        if n > u32::MAX as usize {
            return Err(malformed());
        }
        reader.require(8 * (n.div_ceil(64) + n.div_ceil(STEP)) as u128)?;
        let words = reader.words(n.div_ceil(64))?;
        if !n.is_multiple_of(64) && words.last().unwrap() >> (n % 64) != 0 {
            return Err(malformed());
        }
        let mut samples = Vec::new();
        samples
            .try_reserve_exact(n.div_ceil(STEP))
            .map_err(|_| io::ErrorKind::OutOfMemory)?;
        let mut ones = 0;
        for region in words.chunks(GROUP) {
            let mut actual = (ones as u64) << 32;
            for (lane, slice) in region.chunks(WORDS).enumerate() {
                let count = slice.iter().map(|v| v.count_ones() as usize).sum::<usize>();
                ones += count;
                if lane + 1 < LANES {
                    actual |= (count as u64) << (FIELD * lane);
                }
            }
            if reader.word()? != actual {
                return Err(malformed());
            }
            samples.push(actual);
        }
        Ok(Self {
            n,
            ones,
            words,
            samples,
            sparse: true,
        })
    }
}

/// Bit zero selects subject boundaries. Bit d+1 selects predicate
/// layer d in stable low-bit-first order. Zero preserves the old image.
#[derive(Default, Clone, Copy, PartialEq, Eq, Debug)]
pub(in super::super) struct SupportRanks(u64);

impl SupportRanks {
    pub(in super::super) fn requested(m: usize, predicates: usize) -> Self {
        let mode = std::env::var("TL_SUCCINCT_RANK").unwrap_or_default();
        Self::choose(m, predicates, &mode)
    }

    pub(in super::super) fn choose(m: usize, predicates: usize, mode: &str) -> Self {
        let bits = width(predicates);
        if bits > 32 || m > u32::MAX as usize {
            return Self::default();
        }
        let mask = match mode {
            "subject" => 1,
            "predicate" => ((1 << bits) - 1) << 1,
            "front5" => ((1 << bits.min(5)) - 1) << 1,
            "support" => (1 << (1 + bits)) - 1,
            _ => 0,
        };
        Self::checked(mask, m, predicates).unwrap_or_default()
    }

    pub(in super::super) fn checked(mask: u64, m: usize, predicates: usize) -> io::Result<Self> {
        let bits = width(predicates);
        if mask != 0
            && (m > u32::MAX as usize
                || bits > 32
                || mask >> (bits + 1) != 0
                || (m.div_ceil(super::STEP) - m.div_ceil(STEP)) * mask.count_ones() as usize <= 1)
        {
            return Err(malformed());
        }
        Ok(Self(mask))
    }

    pub(in super::super) fn mask(self) -> u64 {
        self.0
    }

    pub(in super::super) fn of(subjects: &Bits, predicates: &Matrix) -> Self {
        let mut mask = u64::from(subjects.sparse);
        for (d, layer) in predicates.layers.iter().enumerate() {
            if layer.sparse {
                mask |= 2 << d;
            }
        }
        Self(mask)
    }

    pub(in super::super) fn end_bound(self) -> u64 {
        // The dense guard retains A70's allowance for 16 layers.
        // A sparse select takes <= 32 words. A sparse rank takes <= 9.
        let subject = if self.0 & 1 == 0 { 224 } else { 256 };
        let sparse = (self.0 >> 1).count_ones() as u64;
        subject + 16 * 24 + sparse * (72 - 24)
    }

    pub(in super::super) fn apply(self, subjects: &mut Bits, predicates: &mut Matrix) {
        if self.0 & 1 != 0 {
            subjects.sparsify();
        }
        self.apply_layers(predicates);
    }

    fn apply_layers(self, predicates: &mut Matrix) {
        if self.0 != 0 {
            for (d, layer) in predicates.layers.iter_mut().enumerate() {
                if self.0 & (2 << d) != 0 {
                    layer.sparsify();
                }
            }
        }
    }

    pub(in super::super) fn write_subjects(
        self,
        mut subjects: Bits,
        out: &mut Encoder,
    ) -> io::Result<()> {
        if self.0 & 1 != 0 {
            subjects.sparsify();
        }
        subjects.encode(out)
    }

    pub(in super::super) fn write_predicates(
        self,
        mut predicates: Matrix,
        out: &mut Encoder,
    ) -> io::Result<()> {
        self.apply_layers(&mut predicates);
        predicates.encode(out)
    }

    pub(in super::super) fn restore(
        self,
        reader: &mut Decoder,
        m: usize,
        counts: [usize; 2],
    ) -> io::Result<(Bits, Matrix)> {
        let [subjects, predicates] = counts;
        if self.0 != 0 {
            // Reject a truncated matrix before allocating even its first vector.
            let selected = self.0.count_ones() as u128;
            let dense = (1 + width(predicates)) as u128 - selected;
            let sparse_bytes = 8 * (m.div_ceil(64) + m.div_ceil(STEP)) as u128;
            reader.require(dense * Bits::stream_bytes(m) + selected * sparse_bytes)?;
        }
        let marks = if self.0 & 1 == 0 {
            Bits::decode(reader, m)?
        } else {
            Bits::read_sparse(reader, m)?
        };
        if !marks.valid_starts(subjects) {
            return Err(malformed());
        }
        let matrix = if self.0 >> 1 == 0 {
            Matrix::decode(reader, m, predicates, true)?
        } else {
            let mut layers = Vec::with_capacity(width(predicates));
            for d in 0..width(predicates) {
                layers.push(if self.0 & (2 << d) != 0 {
                    Bits::read_sparse(reader, m)?
                } else {
                    Bits::decode(reader, m)?
                });
            }
            Matrix {
                layers,
                lsd: true,
                fold: None,
            }
        };
        Ok((marks, matrix))
    }
}

#[cfg(test)]
mod tests;
