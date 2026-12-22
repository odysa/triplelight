//! Disjoint target regions for a fixed predicate. A unary representation
//! contributes one product. A joint representation contributes one product
//! per occupied target bucket, with a possibly different source set.
use super::{
    geometry::{cells, Axis, Grid},
    Entry, Screen,
};

#[derive(Clone, Copy)]
pub(in crate::paged) struct Extent {
    axis: Axis,
    bits: u128,
}

impl Extent {
    pub(in crate::paged) fn intervals(self) -> impl Iterator<Item = [u64; 2]> {
        cells(self.bits).map(move |rank| self.axis.interval(rank))
    }

    pub(in crate::paged) fn width(self) -> u128 {
        self.intervals()
            .map(|[lo, hi]| u128::from(hi - lo) + 1)
            .sum()
    }
}

const MAX_JOINT: usize = 10;

/// The target buckets are disjoint. In each active product the occupied
/// source bits are exact for this target bucket when the mask is joint
/// and the predicate interval is a singleton.
pub(in crate::paged) struct Products {
    axes: [Axis; 2],
    rows: [[u128; 2]; MAX_JOINT],
    joint: bool,
}

impl Products {
    pub(in crate::paged) fn regions(&self) -> impl Iterator<Item = (Extent, Extent, bool)> + '_ {
        self.rows.iter().filter_map(|&[x, y]| {
            (x != 0).then_some((
                Extent {
                    axis: self.axes[0],
                    bits: x,
                },
                Extent {
                    axis: self.axes[1],
                    bits: y,
                },
                self.joint,
            ))
        })
    }

    /// Only the full u64 square could need the saturation sentinel.
    /// The sentinel already exceeds any feasible row count plus frontier.
    pub(in crate::paged) fn miss_budget(&self, n: u64) -> Option<u128> {
        let volume = self.regions().fold(0u128, |v, (x, y, _)| {
            v.saturating_add(x.width().saturating_mul(y.width()))
        });
        volume.checked_sub(u128::from(n))
    }
}

impl Screen {
    /// The caller has already checked the predicate against the box.
    pub(in crate::paged) fn products(self, e: Entry, p: u64, side: usize) -> Products {
        let x = 2 * side;
        let y = 2 - x;
        let grid = Grid::new(e, self.tag & 7, self.bins);
        let mut out = Products {
            axes: [grid.axis(x), grid.axis(y)],
            rows: [[0; 2]; MAX_JOINT],
            joint: self.tag >= 8,
        };
        let pred = grid.axis(1).bucket(p);
        if out.joint {
            for bit in cells(self.bits) {
                if grid.digit(bit, 1) == pred {
                    let target = grid.digit(bit, y) as usize;
                    out.rows[target][0] |= 1u128 << grid.digit(bit, x);
                    out.rows[target][1] = 1u128 << target;
                }
            }
        } else {
            let mut masks = [1u128; 3];
            self.marginals(|axis, bits| {
                masks[axis] = bits;
                true
            });
            if masks[1] & (1u128 << pred) != 0 {
                out.rows[0] = [masks[x], masks[y]];
            }
        }
        out
    }
}

#[cfg(test)]
impl Screen {
    pub(in crate::paged) fn quadrants(bits: u128) -> Self {
        Self::new(13, bits, 4)
    }
}
