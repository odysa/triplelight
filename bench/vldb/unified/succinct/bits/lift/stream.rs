//! Bounded pullback of one high-O prefix. Each visited word requests
//! exactly as many child flags as it has eligible positions. Descendant
//! flags return in stable order and are deposited into the parent word.
//! There is no materialized mask at any depth.
use super::{deposit, inspect, low, Bits, Matrix, Span, Work};

/// A byte with k available slots has only 2^k legal packed inputs.
/// Summing over the 256 availability masks gives 3^8 output bytes.
const fn build_table() -> ([u16; 256], [u8; 6561]) {
    let mut base = [0; 256];
    let mut values = [0; 6561];
    let mut next = 0usize;
    let mut mask = 0usize;
    while mask < 256 {
        base[mask] = next as u16;
        let mut set = 0usize;
        loop {
            values[next] = set as u8;
            next += 1;
            set = set.wrapping_sub(mask) & mask;
            if set == 0 {
                break;
            }
        }
        mask += 1;
    }
    assert!(next == 6561);
    (base, values)
}
static TABLE: ([u16; 256], [u8; 6561]) = build_table();

#[inline]
pub(super) fn lane_deposit(mut packed: u64, mut available: u64) -> u64 {
    let mut word = 0;
    let mut shift = 0;
    while packed != 0 {
        let mask = available as u8;
        let n = mask.count_ones();
        let offset = (packed & ((1 << n) - 1)) as usize;
        let index = TABLE.0[mask as usize] as usize + offset;
        word |= (TABLE.1[index] as u64) << shift;
        shift += 8;
        available >>= 8;
        packed >>= n;
    }
    word
}

#[derive(Default, Clone, Copy)]
struct Gate {
    at: usize,
    word: u64,
    flip: u64,
}

impl Gate {
    /// Cursor positions need not be aligned. Keep the last inspected
    /// word when a parent consumed only part of its stream.
    #[inline]
    fn read(&mut self, plane: &Bits, n: usize, w: &mut Work) -> u64 {
        let index = self.at / 64;
        let offset = self.at % 64;
        if offset == 0 {
            self.word = inspect(&plane.words, index, w);
        }
        let mut bits = self.word >> offset;
        if offset + n > 64 {
            self.word = inspect(&plane.words, index + 1, w);
            bits |= self.word << (64 - offset);
        }
        self.at += n;
        (bits ^ self.flip) & low(n)
    }
}

fn pull<const TABLES: bool>(planes: &[Bits], gates: &mut [Gate], n: usize, w: &mut Work) -> u64 {
    let (head, rest) = gates.split_first_mut().unwrap();
    let eligible = head.read(&planes[0], n, w);
    if eligible == 0 || rest.is_empty() {
        return eligible;
    }
    let k = eligible.count_ones() as usize;
    let selected = pull::<TABLES>(&planes[1..], rest, k, w);
    if selected == 0 {
        0
    } else if selected == low(k) {
        eligible
    } else if TABLES {
        lane_deposit(selected, eligible)
    } else {
        deposit(selected, eligible)
    }
}

impl Matrix {
    pub(in super::super::super) fn project_prefix(
        &self,
        region: Span,
        window: (usize, u32),
        tables: bool,
        w: &mut Work,
        mut take: impl FnMut(usize, &mut Work),
    ) {
        let (remaining, base) = window;
        let depth = self.layers.len() - remaining;
        let mut gates = [Gate::default(); 32];
        let mut interval = region.clone();
        debug_assert!(depth > 0 && (!self.lsd || remaining == 0));
        for (d, gate) in gates[..depth].iter_mut().enumerate() {
            let plane = &self.layers[d];
            gate.at = interval.start;
            if !gate.at.is_multiple_of(64) {
                gate.word = inspect(&plane.words, gate.at / 64, w);
            }
            let b = ((base >> self.shift(d)) & 1) as usize;
            gate.flip = if b == 0 { u64::MAX } else { 0 };
            interval = plane.split(interval, w)[b].clone();
            if interval.is_empty() {
                return;
            }
            w.buffered += 1;
        }
        for first in region.clone().step_by(64) {
            let n = (region.end - first).min(64);
            let mut mask = if tables {
                pull::<true>(&self.layers, &mut gates[..depth], n, w)
            } else {
                pull::<false>(&self.layers, &mut gates[..depth], n, w)
            };
            while mask != 0 {
                take(first + mask.trailing_zeros() as usize, w);
                mask &= mask - 1;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn deposit_table_covers_every_mask_and_submask() {
        for mask in 0..=255u64 {
            for packed in 0..1 << mask.count_ones() {
                assert_eq!(deposit(packed, mask), lane_deposit(packed, mask));
                assert_eq!(
                    deposit(packed << 3, (mask << 56) | 7),
                    lane_deposit(packed << 3, (mask << 56) | 7)
                );
            }
        }
    }

    #[test]
    fn recursive_pull_matches_direct_window_filter() {
        let input = (0..691).map(|i| (i * 79 + i / 7) % 157).collect::<Vec<_>>();
        let matrix = Matrix::new(input.clone(), 157, false);
        for region in [0..691, 1..490, 65..89, 273..547, 639..691] {
            for rest in 0..8 {
                for high in (0..256).step_by(1 << rest) {
                    let expected = region
                        .clone()
                        .filter(|&i| input[i] >> rest == high >> rest)
                        .collect::<Vec<_>>();
                    for tables in [false, true] {
                        let mut actual = Vec::new();
                        matrix.project_prefix(
                            region.clone(),
                            (rest, high as u32),
                            tables,
                            &mut Work::default(),
                            |i, _| actual.push(i),
                        );
                        assert_eq!(actual, expected, "{region:?} {rest} {high}");
                    }
                }
            }
        }
    }
}
