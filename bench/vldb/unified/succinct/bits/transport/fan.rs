//! Consume several leading wavelet digits without permuting a recovered
//! suffix vector at every level. A prefix sees its source positions in
//! stable order, so each bitplane segment needs only a sequential cursor.
use super::{inspect, Bits, Work};

#[derive(Default, Clone, Copy)]
struct Cursor {
    word: u64,
    start: usize,
    available: usize,
}

impl Cursor {
    #[inline]
    fn take(&mut self, layer: &Bits, w: &mut Work) -> usize {
        if self.available == 0 {
            self.word = inspect(&layer.words, self.start / 64, w) >> (self.start % 64);
            self.available = 64 - self.start % 64;
            self.start += self.available;
        }
        self.available -= 1;
        let digit = (self.word & 1) as usize;
        self.word >>= 1;
        digit
    }
}

/// Breadth-first node numbers encode prefixes with a leading one.
/// Internal nodes consume one bit, leaves consume one suffix.
fn widen<const D: usize>(layers: &[Bits], suffix: &[u16], w: &mut Work) -> Vec<u32> {
    debug_assert_eq!(layers.len(), D);
    let mut cursor = [Cursor::default(); 256];
    let mut starts = [0usize; 512];
    for (d, layer) in layers.iter().enumerate() {
        for node in (1 << d)..(2 << d) {
            let start = starts[node];
            let ones = layer.rank(start, w);
            cursor[node].start = start;
            starts[2 * node] = start - ones;
            starts[2 * node + 1] = layer.n - layer.ones + ones;
        }
    }
    w.buffered += (3u64 << D) - 2;
    let mut values = Vec::with_capacity(suffix.len());
    for _ in 0..suffix.len() {
        let mut node = 1;
        for layer in &layers[..D] {
            node = node * 2 + cursor[node].take(layer, w);
        }
        let slot = &mut starts[node];
        let high = ((node - (1 << D)) as u32) << 16;
        values.push(high | suffix[*slot] as u32);
        *slot += 1;
    }
    w.buffered += values.len() as u64;
    values
}

pub(super) fn gather(layers: &[Bits], suffix: &[u16], w: &mut Work) -> Vec<u32> {
    match layers.len() {
        1 => widen::<1>(layers, suffix, w),
        2 => widen::<2>(layers, suffix, w),
        3 => widen::<3>(layers, suffix, w),
        4 => widen::<4>(layers, suffix, w),
        5 => widen::<5>(layers, suffix, w),
        6 => widen::<6>(layers, suffix, w),
        7 => widen::<7>(layers, suffix, w),
        8 => widen::<8>(layers, suffix, w),
        _ => unreachable!("limited to 1..=8 leading digits"),
    }
}
