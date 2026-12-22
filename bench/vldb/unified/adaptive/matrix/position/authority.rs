//! Replace a local alphabet and transmitted rank planes by one
//! occurrence-ordered ID column when that wins on total payload.
use super::{ends, mark, write_ends, Positions, Shape, Strategy, LIMIT};
use crate::adaptive::{
    image::{guard, Input},
    packed::{local_bytes, Endpoints, Layout, SlotRanks, Synthesis},
    Coalescing, Compression, OccurrenceOrder,
};
use std::io;

fn packed(n: usize, span: u64) -> usize {
    8 * (n * (64 - span.leading_zeros() as usize)).div_ceil(64)
}

fn marked(ends: &[usize]) -> bool {
    ends.windows(2).any(|w| w[1] - w[0] != ends[1])
}

/// Stable placement by the other endpoint recovers an increasing
/// list at every peer, independently of physical identifier widths.
fn ranked(pairs: &[[u32; 2]], target: usize, cuts: &[usize]) -> Vec<u8> {
    let mut offsets = cuts.to_vec();
    let mut ranks = vec![0u8; pairs.len()];
    for e in pairs {
        let i = &mut offsets[e[1 - target] as usize];
        ranks[*i] = e[target] as u8;
        *i += 1;
    }
    ranks
}

struct Offer {
    bytes: usize,
    target: Option<usize>,
    private: [bool; 2],
}

/// Hold the ordinary matrix decision while either alphabet may move
/// into a shared page. Relabeling by rank preserves both partitions.
pub(in crate::adaptive) struct Assignment {
    cuts: [Vec<usize>; 2],
    shape: Shape,
    extra: usize,
    order: OccurrenceOrder,
    maxima: [u8; 2],
}

impl Assignment {
    pub(in crate::adaptive) fn fit(
        dims: [usize; 2],
        pairs: &[[u32; 2]],
        order: OccurrenceOrder,
    ) -> Self {
        let cuts = [0, 1].map(|j| ends(pairs, j, dims[j]));
        let (shape, extra) = Shape::fit(pairs, dims, &cuts, Strategy::Repaired);
        // A rank projection is strictly monotone. Its three prices
        // reuse these same two counts without retaining either list.
        let maxima = if matches!(order, OccurrenceOrder::Minimum { .. }) {
            [0, 1].map(|j| {
                if dims[j] == pairs.len() || dims[j] == 1 {
                    return 0;
                }
                let ends = &cuts[1 - j];
                super::prefix::maximum(&ranked(pairs, j, ends), ends)
            })
        } else {
            [0; 2]
        };
        Self {
            cuts,
            shape,
            extra,
            order,
            maxima,
        }
    }

    /// Total variable bytes and occurrence side, if any. The header
    /// charge is invariant across local and projected choices.
    fn price(&self, labels: &[Vec<u64>; 2], projected: Option<usize>) -> Offer {
        let n = *self.cuts[0].last().unwrap();
        let dims = labels.each_ref().map(Vec::len);
        let span = [0, 1].map(|j| {
            if projected == Some(j) {
                dims[j] as u64 - 1
            } else {
                labels[j].last().unwrap() - labels[j][0]
            }
        });
        let (dictionary, events) = match self.order {
            OccurrenceOrder::Minimum {
                policy: Compression::PrivateLabels,
                ..
            } => (true, false),
            OccurrenceOrder::Minimum {
                policy: Compression::PrivateEvents,
                ..
            } => (false, true),
            OccurrenceOrder::Minimum {
                policy: Compression::PrivateBoth,
                ..
            } => (true, true),
            _ => (false, false),
        };
        let local = [0, 1].map(|j| {
            if dictionary || events {
                local_bytes(dims[j], span[j])
            } else {
                None
            }
        });
        let mut gaps = [0, 1].map(|j| packed(dims[j], span[j] - (dims[j] as u64 - 1)));
        let sorted = [0, 1].map(|j| {
            if let Some(size) = local[j].filter(|&v| dictionary && v < gaps[j]) {
                gaps[j] = size;
                true
            } else {
                false
            }
        });
        let mut best = Offer {
            bytes: gaps[0] + gaps[1] + self.shape.bytes(dims, n),
            target: None,
            private: sorted,
        };
        for (j, x) in span.into_iter().enumerate() {
            if x == 0 {
                continue;
            }
            let runs = n.div_ceil(8) * usize::from(marked(&self.cuts[1 - j]));
            let body = match self.order {
                OccurrenceOrder::Minimum { policy, .. } if policy != Compression::KeepOwner => {
                    let width = 64 - x.leading_zeros() as usize;
                    super::prefix::floor(n, width, self.maxima[j]).0
                }
                _ => packed(n, x),
            };
            let rank_cost = local[j].filter(|_| events).map(|size| {
                let width = (usize::BITS - (dims[j] - 1).leading_zeros()) as usize;
                size + super::prefix::floor(n, width, self.maxima[j]).0
            });
            let direct = rank_cost.map_or(body, |v| v.min(body)) + gaps[1 - j] + runs;
            if direct < best.bytes {
                let mut private = sorted;
                private[j] = rank_cost.is_some_and(|v| v < body);
                best = Offer {
                    bytes: direct,
                    target: Some(j),
                    private,
                };
            }
        }
        best
    }

    pub(in crate::adaptive) fn credits(&self, labels: &[Vec<u64>; 2]) -> [usize; 2] {
        let local = self.price(labels, None).bytes;
        [0, 1].map(|j| local - self.price(labels, Some(j)).bytes)
    }

    pub(in crate::adaptive) fn encode(
        self,
        labels: &[Vec<u64>; 2],
        pairs: &[[u32; 2]],
    ) -> (Endpoints, Positions) {
        let n = pairs.len();
        let dims = labels.each_ref().map(Vec::len);
        let Offer {
            target, private, ..
        } = self.price(labels, None);
        let Self {
            cuts: ends,
            shape,
            extra,
            order,
            maxima,
        } = self;
        let Some(minor) = target else {
            return (
                Endpoints::install(labels, None, private),
                Positions::assemble(pairs, dims, ends, shape, extra),
            );
        };
        let major = 1 - minor;
        let mut ranks = ranked(pairs, minor, &ends[major]);
        let mut marks = Vec::new();
        if marked(&ends[major]) {
            marks.resize(n.div_ceil(8), 0);
            write_ends(&mut marks, &ends[major]);
        }
        // The transient inverse uses logical order. After its last use
        // the rank vector can be permuted in place for physical emission.
        let grid = Positions::generated(dims, major, &marks, &ranks);
        let mut coalesced = false;
        let layout = match order {
            OccurrenceOrder::Minimum { prices, policy } => {
                let span = if private[minor] {
                    (dims[minor] - 1) as u64
                } else {
                    labels[minor].last().unwrap() - labels[minor][0]
                };
                let (layout, linked) = super::prefix::cheapest(
                    &mut ranks,
                    &ends[major],
                    major,
                    prices,
                    64 - span.leading_zeros() as usize,
                    maxima[minor],
                    policy == Compression::MaxRepeats,
                );
                coalesced = linked;
                layout
            }
            OccurrenceOrder::Coalesced { prices, fee, mode } => {
                let span = labels[minor].last().unwrap() - labels[minor][0];
                let width = 64 - span.leading_zeros() as usize;
                if mode == Coalescing::AfterPlacement {
                    let layout =
                        super::prefix::optimize(&mut ranks, &ends[major], major, prices, false);
                    let literals = 1 + ranks.windows(2).filter(|w| w[0] != w[1]).count();
                    coalesced =
                        fee > 0 && packed(literals, span) + (n - 1).div_ceil(8) < packed(n, span);
                    layout
                } else {
                    let (layout, admit) =
                        super::prefix::choose(&mut ranks, &ends[major], major, prices, fee, width);
                    coalesced = admit && mode != Coalescing::Unpacked;
                    layout
                }
            }
            OccurrenceOrder::Price(price) => {
                if super::turn::orient(&mut ranks, &ends[major], price) {
                    Layout::Cyclic
                } else {
                    Layout::Ascending
                }
            }
            OccurrenceOrder::Prefixes {
                prices,
                cyclic_only,
            } => super::prefix::optimize(&mut ranks, &ends[major], major, prices, cyclic_only),
        };
        let axes = Endpoints::install(labels, Some((minor, &ranks, layout, coalesced)), private);
        (axes, grid)
    }
}

impl Positions {
    /// Derive the bit-sliced occurrence ranks for local consumption.
    /// Their source column is already part of the opposite axis.
    fn generated(dims: [usize; 2], major: usize, marks: &[u8], ranks: &[u8]) -> Self {
        let n = ranks.len();
        let step = n.div_ceil(8);
        let shape = Shape::Planes {
            major,
            marked: !marks.is_empty(),
        };
        let mut data = vec![0u8; shape.bytes(dims, n)];
        data[..marks.len()].copy_from_slice(marks);
        for (i, &rank) in ranks.iter().enumerate() {
            let mut bits = rank;
            while bits != 0 {
                let lane = bits.trailing_zeros() as usize;
                mark(&mut data[marks.len() + lane * step..], i);
                bits &= bits - 1;
            }
        }
        Self {
            dims,
            n,
            shape,
            data: data.into_boxed_slice(),
            stored: marks.len(),
        }
    }

    pub(in crate::adaptive::matrix) fn boundaries<'a>(
        src: &mut Input<'a>,
        n: usize,
        tag: u8,
        major: usize,
        labels: usize,
    ) -> io::Result<(&'a [u8], impl ExactSizeIterator<Item = bool> + 'a)> {
        guard(
            (1..=LIMIT).contains(&n)
                && (12..=15).contains(&tag)
                && usize::from(tag & 1) == major
                && (1..=n).contains(&labels),
        )?;
        let mask = if tag & 2 != 0 {
            Some(src.take(n.div_ceil(8))?)
        } else {
            None
        };
        guard(super::Runs::new(n, labels, mask).valid())?;
        let bits = mask.unwrap_or_default();
        let ends = (0..n).map(move |i| {
            if bits.is_empty() {
                (i + 1).is_multiple_of(n / labels)
            } else {
                bits[i / 8] & (1 << (i % 8)) != 0
            }
        });
        Ok((bits, ends))
    }

    pub(in crate::adaptive::matrix) fn recover(
        src: &mut Input,
        dims: [usize; 2],
        n: usize,
        tag: u8,
        ranks: SlotRanks,
        usage: &mut Synthesis,
    ) -> io::Result<Self> {
        // Derive orientation independently from the matrix tag.
        // Only the event column can certify agreement with its shape.
        let major = usize::from(tag & 1);
        let (marks, ends) = Self::boundaries(src, n, tag, major, dims[major])?;
        let ordered = ranks.ordered(major, ends, !marks.is_empty(), usage)?;
        let grid = Self::generated(dims, major, marks, &ordered);
        guard(grid.valid())?;
        Ok(grid)
    }
}
