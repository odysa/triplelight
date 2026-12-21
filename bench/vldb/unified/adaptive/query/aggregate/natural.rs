//! Degree projection from transmitted values. At a peer boundary the
//! next value may fall. Inside a peer it must strictly increase. Split
//! only at the falls and merge those stretches for the opposite side.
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
        let grid = Matrix::open(src, axes.each_ref().map(Axis::len), n, None)?;
        for (side, k) in self.selected.into_iter().enumerate() {
            if let Some(k) = k {
                degrees(&axes, &grid, n, side, self.work, |id, m| {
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
        let (mut src, fragmented, routed) = Input::new(image)?;
        guard(!fragmented && !routed)?;
        let size = src.u32()?;
        let total = src.u64()?;
        guard(size as u64 <= total && size <= image.len() / 12)?;
        let mut out = Output::default();
        let mut prior = None;
        let mut seen = 0;
        for _ in 0..size {
            let predicate = src.u64()?;
            let n = src.u32()?;
            work.read_bytes += 12;
            guard(prior.is_none_or(|p| p < predicate))?;
            prior = Some(predicate);
            seen += n as u64;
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
            .fragment(&mut src, n)?;
        }
        guard(seen == total)?;
        src.finish()?;
        Ok(out)
    }
}
