//! Cut both stable orderings into equal-size edge blocks. Each edge
//! contributes two opposing block labels. Their common block pair
//! determines a tile. One permutation inside that tile carries the
//! residual pairing of the two physical ordinals.
use super::{malformed, Bands, Bits, Decoder, Encoder, Head, Matrix, Work};
use std::io;
mod compile;
mod navigation;
#[cfg(test)]
mod tests;
mod wires;

const MAX_SHIFT: usize = 15;

pub(super) struct Paired {
    objects: Bits,
    columns: Matrix,
    wires: wires::Wires,
    shift: usize,
}

impl Bands {
    fn mirrored(starts: Bits, labels: Matrix, paired: Paired) -> Self {
        Self {
            starts,
            labels,
            head: Head::Paired(Box::new(paired)),
            shift: 0,
            child: None,
            excess: None,
            navigation: Default::default(),
        }
    }

    fn pair_data(&self) -> Option<&Paired> {
        match &self.head {
            Head::Paired(p) => Some(p),
            _ => None,
        }
    }

    pub(in super::super) fn is_paired(&self) -> bool {
        self.pair_data().is_some()
    }

    pub(super) fn encode_pair(&self, out: &mut Encoder) -> io::Result<()> {
        let paired = self.pair_data().unwrap();
        out.header(&[paired.shift as u64])?;
        self.starts.encode(out)?;
        self.labels.encode(out)?;
        paired.objects.encode(out)?;
        // All coarse cell counts can be recovered from either projection.
        // Charge the entire second stream as a conservative upper bound.
        paired.columns.replica(out)?;
        paired.wires.encode(out)
    }

    pub(in super::super) fn decode_pair(
        input: &mut Decoder,
        n: usize,
        m: usize,
        objects: usize,
    ) -> io::Result<Self> {
        let shift = input.number()?;
        if n == 0 || !(1..=MAX_SHIFT).contains(&shift) {
            return Err(malformed());
        }
        let blocks = n.div_ceil(1 << shift);
        let starts = Bits::decode(input, n)?;
        let labels = Matrix::decode(input, n, blocks, false)?;
        let object_starts = Bits::decode(input, n)?;
        if !starts.valid_starts(m) || !object_starts.valid_starts(objects) {
            return Err(malformed());
        }
        let paired = Paired {
            objects: object_starts,
            columns: Matrix::decode(input, n, blocks, false)?,
            wires: wires::Wires::decode(input, n)?,
            shift,
        };
        Ok(Self::mirrored(starts, labels, paired))
    }
}
