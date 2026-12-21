//! A tile permutation is stored once, as a product of two involutions
//! on its moved points. Swapping the evaluation order gives the inverse.
//! Global terminal offsets remain valid because cycles never cross tiles.
use super::super::super::bits::inspect;
use super::{malformed, Bits, Decoder, Encoder, Work};
use std::io;

#[derive(Default)]
pub(super) struct Builder {
    moved: Vec<u64>,
    pairs: Vec<[u16; 2]>,
    bits: Vec<u64>,
    directory: Vec<u64>,
    seen: Vec<bool>,
    cycle: Vec<usize>,
    factors: Vec<[u16; 2]>,
}

pub(super) struct Wires {
    active: Bits,
    directory: Vec<u64>,
    bits: Vec<u64>,
}

fn delta(i: usize, j: usize) -> u16 {
    let d = j as i32 - i as i32;
    ((d << 1) ^ (d >> 31)) as u16
}

impl Builder {
    pub(super) fn new(n: usize) -> Self {
        Self {
            moved: vec![0; n.div_ceil(64)],
            ..Self::default()
        }
    }

    /// For a cycle v_0..v_(k-1), reflect index t about 1-t and then
    /// 2-t (mod k). Their product is t+1. Start at the least position
    /// in the cycle to select a canonical pair of reflections.
    pub(super) fn tile(&mut self, start: usize, pi: &[u16]) {
        if pi.len() < 2 || pi.iter().enumerate().all(|(i, &v)| i == usize::from(v)) {
            return;
        }
        self.seen.clear();
        self.seen.resize(pi.len(), false);
        self.factors.clear();
        self.factors.resize(pi.len(), [0, 0]);
        for (i, &target) in pi.iter().enumerate() {
            if self.seen[i] || usize::from(target) == i {
                continue;
            }
            let mut j = i;
            self.cycle.clear();
            while !self.seen[j] {
                self.seen[j] = true;
                self.cycle.push(j);
                j = usize::from(pi[j]);
            }
            assert_eq!(j, i);
            let k = self.cycle.len();
            for (t, &v) in self.cycle.iter().enumerate() {
                let a = self.cycle[(k + 1 - t) % k];
                let b = self.cycle[(k + 2 - t) % k];
                self.factors[v] = [delta(v, a), delta(v, b)];
            }
        }
        for i in 0..pi.len() {
            if self.seen[i] {
                let slot = start + i;
                self.moved[slot / 64] |= 1 << (slot % 64);
                self.pairs.push(self.factors[i]);
                if self.pairs.len() == 64 {
                    self.flush();
                }
            }
        }
    }

    fn flush(&mut self) {
        if self.pairs.is_empty() {
            return;
        }
        let mut descriptor = (self.bits.len() as u64) << 16;
        for stage in 0..2 {
            let bits = self.pairs.iter().fold(0u16, |v, a| v | a[stage]);
            let width = (16 - bits.leading_zeros()) as usize;
            descriptor |= (width as u64) << (stage * 8);
            if width > 0 {
                let base = self.bits.len();
                self.bits
                    .resize(base + (self.pairs.len() * width).div_ceil(64), 0);
                for (i, pair) in self.pairs.iter().enumerate() {
                    let at = i * width;
                    let w = base + at / 64;
                    let value = u64::from(pair[stage]);
                    self.bits[w] |= value << (at % 64);
                    if at % 64 + width > 64 {
                        self.bits[w + 1] |= value >> (64 - at % 64);
                    }
                }
            }
        }
        self.directory.push(descriptor);
        self.pairs.clear();
    }

    pub(super) fn finish(mut self, n: usize) -> Wires {
        self.flush();
        Wires {
            active: Bits::from_words(n, self.moved),
            directory: self.directory,
            bits: self.bits,
        }
    }
}

fn fields(desc: u64) -> (usize, [usize; 2]) {
    (
        (desc >> 16) as usize,
        [(desc & 255) as usize, ((desc >> 8) & 255) as usize],
    )
}

impl Wires {
    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        self.active.encode(out)?;
        out.directory(&self.directory)?;
        out.payload(&self.bits)
    }

    pub(super) fn decode(input: &mut Decoder, n: usize) -> io::Result<Self> {
        let active = Bits::decode(input, n)?;
        let directory = input.words(active.ones().div_ceil(64))?;
        let mut len = 0;
        for (i, &desc) in directory.iter().enumerate() {
            let (base, widths) = fields(desc);
            let count = (active.ones() - i * 64).min(64);
            if base != len || widths.iter().any(|&v| v > 16) || widths == [0, 0] {
                return Err(malformed());
            }
            for width in widths {
                len += (width * count).div_ceil(64);
            }
        }
        Ok(Self {
            active,
            directory,
            bits: input.words(len)?,
        })
    }

    fn apply(&self, i: usize, stage: usize, w: &mut Work) -> usize {
        let k = self.active.rank(i, w);
        let (mut base, widths) = fields(inspect(&self.directory, k / 64, w));
        let width = widths[stage];
        if width == 0 {
            return i;
        }
        if stage == 1 {
            let count = (self.active.ones() - k / 64 * 64).min(64);
            base += (widths[0] * count).div_ceil(64);
        }
        let at = (k % 64) * width;
        let pos = base + at / 64;
        let mut raw = inspect(&self.bits, pos, w) >> (at % 64);
        if at % 64 + width > 64 {
            raw |= inspect(&self.bits, pos + 1, w) << (64 - at % 64);
        }
        let v = (raw & ((1 << width) - 1)) as isize;
        i.checked_add_signed((v >> 1) ^ -(v & 1)).unwrap()
    }

    pub(super) fn translate(&self, slot: usize, inverse: bool, w: &mut Work) -> usize {
        if !self.active.test(slot, w) {
            return slot;
        }
        let next = self.apply(slot, usize::from(inverse), w);
        self.apply(next, usize::from(!inverse), w)
    }
}
