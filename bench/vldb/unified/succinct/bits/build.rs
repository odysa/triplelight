//! Builder symbol widths are independent of external RDF IDs. The compact
//! path counts the next partition while writing the current one.
use super::{width, Bits, Fold, Matrix};

pub(in super::super) trait Code: Copy + Default {
    fn ordinal(x: usize) -> Self;
    fn value(self) -> usize;
    fn finish(input: Vec<Self>, sigma: usize, lsd: bool) -> Matrix {
        Self::compile(input, sigma, lsd, None)
    }

    fn compile(input: Vec<Self>, sigma: usize, lsd: bool, fold: Option<Fold>) -> Matrix;
}

impl Code for usize {
    fn value(self) -> usize {
        self
    }

    fn ordinal(x: usize) -> Self {
        x
    }

    fn compile(input: Vec<Self>, sigma: usize, lsd: bool, fold: Option<Fold>) -> Matrix {
        Matrix::compile(input, sigma, lsd, fold)
    }
}

impl Code for u32 {
    fn value(self) -> usize {
        self as usize
    }

    fn ordinal(x: usize) -> Self {
        x.try_into()
            .expect("compact build requires 32-bit ordinals")
    }

    fn compile(mut input: Vec<Self>, sigma: usize, lsd: bool, fold: Option<Fold>) -> Matrix {
        let levels = fold.map_or(width(sigma), Fold::levels);
        let mut layers = Vec::with_capacity(levels);
        let n = input.len();
        if levels == 0 {
            return Matrix {
                layers,
                lsd,
                fold: fold.map(Box::new),
            };
        }
        let shift = |d| if lsd { d } else { levels - 1 - d };
        let mut ones: usize = input.iter().map(|v| (v >> shift(0) & 1) as usize).sum();
        let mut next = vec![0; if levels == 1 { 0 } else { n }];
        for d in 0..levels {
            let range = fold.map_or(0..n, |f| f.plane(d, n));
            let length = range.len();
            let mut words = Vec::with_capacity(length.div_ceil(64));
            let current = shift(d);
            if d + 1 == levels {
                for chunk in input[range].chunks(64) {
                    let mut word = 0;
                    for (i, &v) in chunk.iter().enumerate() {
                        word |= u64::from(v >> current & 1) << i;
                    }
                    words.push(word);
                }
            } else {
                let after = shift(d + 1);
                // Exterior high digits are encoded as zero, so the lookahead count
                // is valid even at the first transition to a local plane.
                let mut cursor = [range.start, range.end - ones];
                ones = 0;
                for chunk in input[range].chunks(64) {
                    let mut word = 0;
                    for (i, &v) in chunk.iter().enumerate() {
                        let bit = v >> current & 1;
                        word |= u64::from(bit) << i;
                        let pos = &mut cursor[bit as usize];
                        next[*pos] = v;
                        *pos += 1;
                        ones += (v >> after & 1) as usize;
                    }
                    words.push(word);
                }
                std::mem::swap(&mut input, &mut next);
            }
            layers.push(Bits::from_words(length, words));
        }
        Matrix {
            layers,
            lsd,
            fold: fold.map(Box::new),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn partition_with_lookahead_is_identical_at_each_layer() {
        for n in [0, 1, 63, 64, 65, 383, 512, 1025] {
            for bits in [0, 1, 2, 3, 8, 16, 17, 23, 31, 32] {
                let sigma = 1usize << bits;
                let values: Vec<_> = (0..n)
                    .map(|i: u32| (i.wrapping_mul(0x9e3779b9).rotate_left(9) as usize) % sigma)
                    .collect();
                for lsd in [false, true] {
                    let expected = usize::finish(values.clone(), sigma, lsd);
                    let actual = u32::finish(
                        values.iter().copied().map(u32::ordinal).collect(),
                        sigma,
                        lsd,
                    );
                    assert_eq!(actual.layers.len(), expected.layers.len());
                    for (a, b) in actual.layers.iter().zip(&expected.layers) {
                        assert_eq!(a.words, b.words);
                        assert_eq!(a.samples, b.samples);
                        assert_eq!(a.ones, b.ones);
                    }
                }
            }
        }
    }
}
