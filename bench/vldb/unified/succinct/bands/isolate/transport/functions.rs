//! Bulk materialization for independent functions over one support.
//! The original mask path remains the admission fallback.
use super::super::lanes::Function;
use super::{Bits, Detached, Span, Work};
use std::sync::OnceLock;

pub(super) fn route() -> (bool, bool) {
    static ROUTE: OnceLock<(bool, bool)> = OnceLock::new();
    *ROUTE.get_or_init(|| match std::env::var("TL_SUCCINCT_LANE_SCAN").as_deref() {
        Ok("both") => (true, true),
        Ok("carry") => (true, false),
        Ok("restore") => (false, true),
        _ => (false, false),
    })
}

impl Detached {
    pub(super) fn gather_adaptive(
        &self,
        region: (&Span, usize),
        input: &[u32],
        output: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) -> usize {
        if self.lanes.count() != 0 && route().0 {
            if let Some(mass) = self.gather_lanes(region, input, output, tmp, w) {
                return mass;
            }
        }
        self.gather(region.0, region.1, input, output, w)
    }

    /// Place each lane's terminal runs in global object order using
    /// one directory of offsets and one reusable bounded payload pair.
    pub(super) fn gather_lanes(
        &self,
        (rows, base): (&Span, usize),
        input: &[u32],
        output: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) -> Option<usize> {
        let g = self.lanes.count();
        let m = rows.len();
        let k = self.columns.len();
        let workspace = if self.lanes.vertical() || self.lanes.shifted() {
            k
        } else {
            k + m + m / 2
        };
        if g == 0 || tmp.len() < workspace {
            return None;
        }
        if m == 0 {
            return Some(0);
        }
        let mass = self.lanes.mass(rows, w);
        let (offsets, rest) = tmp.split_at_mut(k);
        let mut at = output.len() - mass;
        for (pos, c) in offsets.iter_mut().zip(&self.columns) {
            *pos = at as u32;
            w.read_bytes += 8;
            at += self.span(c, rows, w).len();
        }
        debug_assert_eq!(at, output.len());
        if self.lanes.shifted() {
            for (i, lane) in self.lanes.indices().enumerate() {
                let Function::Shifted(v) = lane else {
                    unreachable!()
                };
                v.scatter(rows.clone(), w, |r, x, w| {
                    let at = &mut offsets[x * g + i];
                    output[*at as usize] = input[self.logical(r, w) - base];
                    *at += 1;
                });
            }
            w.buffered += (2 * mass + k) as u64;
            w.sorted += mass as u64;
            return Some(mass);
        }
        if self.lanes.vertical() {
            // Positions are already in PS order in every plane. One
            // cursor per global column suffices for a stable scatter.
            for (i, lane) in self.lanes.indices().enumerate() {
                let Function::Vertical(v) = lane else {
                    unreachable!()
                };
                for x in rows.clone() {
                    let slot = &mut offsets[v.symbol(x, w) * g + i];
                    output[*slot as usize] = input[self.logical(x, w) - base];
                    *slot += 1;
                }
            }
            w.buffered += (2 * mass + k) as u64;
            w.sorted += mass as u64;
            return Some(mass);
        }
        let (tags, scratch) = rest.split_at_mut(m);
        for (i, lane) in self.lanes.indices().enumerate() {
            let Function::Wavelet(matrix) = lane else {
                unreachable!()
            };
            for (dst, x) in tags.iter_mut().zip(rows.clone()) {
                *dst = input[self.logical(x, w) - base];
            }
            matrix.carry_tail(rows.clone(), tags, scratch, w, &mut |code, run, _| {
                let lo = offsets[code as usize * g + i] as usize;
                output[lo..lo + run.len()].copy_from_slice(run);
                true
            });
        }
        w.buffered += (2 * mass + k) as u64;
        w.sorted += mass as u64;
        Some(mass)
    }

    pub(super) fn restore_lanes(
        &self,
        values: &mut [u32],
        cursor: &mut [u32],
        cuts: &Bits,
        w: &mut Work,
    ) {
        let d = self.support.universe(self.rows);
        let g = self.lanes.count();
        let slots = if self.lanes.vertical() || self.lanes.shifted() {
            0
        } else {
            d
        };
        let mut plane = vec![0u32; slots];
        let mut scratch = vec![0u32; slots / 2];
        for (i, lane) in self.lanes.indices().enumerate() {
            let matrix = match lane {
                Function::Shifted(v) => {
                    v.scatter(0..d, w, |r, x, w| {
                        let row = self.logical(r, w);
                        w.read_bytes += 8;
                        values[cursor[row] as usize] = self.columns[x * g + i].code as u32;
                        cursor[row] += 1;
                    });
                    continue;
                }
                Function::Vertical(v) => {
                    for r in 0..d {
                        let row = self.logical(r, w);
                        values[cursor[row] as usize] =
                            self.columns[v.symbol(r, w) * g + i].code as u32;
                        cursor[row] += 1;
                    }
                    continue;
                }
                Function::Wavelet(matrix) => matrix,
            };
            if i != 0 {
                plane.fill(0);
            }
            matrix.restore_into(&mut plane, &mut scratch, w);
            for (r, &x) in plane.iter().enumerate() {
                let row = self.logical(r, w);
                values[cursor[row] as usize] = self.columns[x as usize * g + i].code as u32;
                cursor[row] += 1;
            }
        }
        if self.lanes.shifted() {
            // The newly constructed delimiter already stores direct
            // row starts even where the lane populations differ.
            for (row, lo) in cuts.positions().enumerate() {
                let part = &mut values[lo..cursor[row] as usize];
                if !part.is_sorted() {
                    part.sort_unstable();
                    w.sorted += part.len() as u64;
                }
            }
            return;
        }
        // No global permutation is needed. Only the g slots of a direct
        // row can be out of order, always followed by its sorted residual.
        for r in 0..d {
            let row = self.logical(r, w);
            let end = cursor[row] as usize;
            let part = &mut values[end - g..end];
            if !part.is_sorted() {
                part.sort_unstable();
                w.sorted += g as u64;
            }
        }
        w.read_bytes += (8 * d * g) as u64;
    }
}
