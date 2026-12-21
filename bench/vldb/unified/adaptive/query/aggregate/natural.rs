//! Degree projection from transmitted values. A fall can occur at an
//! owner boundary or inside a verified physical placement. Split at
//! every fall and merge those stretches for the opposite side.
#[cfg(test)]
mod tests;

use super::degrees;
use crate::{
    adaptive::{
        image::{guard, Input},
        matrix::Matrix,
        packed::{Axis, Endpoints, Natural},
        Relation,
    },
    contract::Work,
};
use std::io;

type Output = [Vec<(u64, u64)>; 2];

struct Request<'a> {
    selected: [Option<usize>; 2],
    out: &'a mut Output,
    work: &'a mut Work,
    stats: &'a mut Natural,
}

impl Request<'_> {
    fn fragment(&mut self, src: &mut Input, n: usize) -> io::Result<()> {
        let Some(axes) = Endpoints::margins(
            src,
            n,
            self.selected,
            self.out,
            self.work,
            self.stats,
            |src, major, d, w| Matrix::boundaries(src, n, major, d, w),
        )?
        else {
            return Ok(());
        };
        let grid = Matrix::open(src, axes.both().each_ref().map(Axis::len), n, None)?;
        for (side, k) in self.selected.into_iter().enumerate() {
            if let Some(k) = k {
                degrees(axes.both(), &grid, n, side, self.work, |id, m| {
                    self.out[k].push((id, m))
                });
            }
        }
        Ok(())
    }
}

impl Relation {
    /// At most two distinct requested margins. A page has one part per
    /// predicate. Validate every part even if neither margin needs it.
    pub(crate) fn natural_degrees(
        image: &[u8],
        requests: [Option<(u64, bool)>; 2],
        work: &mut Work,
        stats: &mut Natural,
    ) -> io::Result<Output> {
        let mut out = Output::default();
        super::super::read_parts(image, work, |src, predicate, n, work| {
            let mut selected = [None; 2];
            for (i, request) in requests.into_iter().enumerate() {
                if let Some((_, reverse)) = request.filter(|&(p, _)| p == predicate) {
                    guard(selected[usize::from(reverse)].replace(i).is_none())?;
                }
            }
            Request {
                selected,
                out: &mut out,
                work,
                stats,
            }
            .fragment(src, n)
        })?;
        Ok(out)
    }
}
