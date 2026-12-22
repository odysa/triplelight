//! Native points use the existing point-only Sweep image. There
//! is no second copy of the image while the columns are loaded.
mod replay;
mod sweep;
use super::{invalid, Body, Breaks, Chains, Column, Image, PredicateMode, Staircase, Work};
use std::io;
pub use sweep::Sweep;

pub(super) fn header(out: &mut dyn io::Write, marker: u8, flags: u8, n: usize) -> io::Result<()> {
    let mut value = *b"TLST0100";
    value[6] = marker;
    value[7] = flags;
    out.write_all(&value)?;
    out.write_all(&(n as u64).to_le_bytes())
}

/// Split the output around the independently streamed term catalog.
pub(in super::super) struct PointSections {
    paths: Chains,
    size: usize,
}

impl PointSections {
    pub fn new(direct: Column, shape: [usize; 2], starts: [Vec<u64>; 2]) -> io::Result<Self> {
        Ok(Self {
            size: direct.len(),
            paths: Chains::from_slots(direct, shape, starts)?,
        })
    }
    pub fn begin(&self, out: &mut dyn io::Write, mode: PredicateMode) -> io::Result<()> {
        header(out, mode.marker(), self.paths.flags(), self.size)
    }
    pub fn finish(&self, out: &mut dyn io::Write) -> io::Result<()> {
        let mut body = Body::default();
        self.paths.register(&mut body);
        body.write(out)
    }
}

/// A validated dense point permutation. The optional measurements
/// cover all instrumented packed probes including cycle checks.
pub struct PointIndex {
    table: Staircase,
    key_limit: usize,
    #[cfg(feature = "footprint")]
    checked: u64,
}

impl PointIndex {
    pub(in super::super) fn load(
        input: &mut dyn io::Read,
        bytes: u64,
        limits: [usize; 3],
    ) -> io::Result<(Self, Breaks)> {
        let mut certificate = Breaks::default();
        let decode = || {
            Staircase::decode(
                Image::new(input, bytes),
                &mut Work::default(),
                Some(&mut certificate),
                Some(limits),
            )
        };
        #[cfg(feature = "footprint")]
        let (result, checked) = super::super::diagnostics::count(decode);
        #[cfg(not(feature = "footprint"))]
        let result = {
            let mut read = decode;
            read()
        };
        Ok((
            Self {
                table: result?,
                key_limit: limits[2],
                #[cfg(feature = "footprint")]
                checked,
            },
            certificate,
        ))
    }
    /// Only the private decoded point image is mutable. Transition
    /// is synchronous and excludes readers and all other writers.
    #[cfg(feature = "orientation")]
    pub fn orient(
        &mut self,
        direction: crate::radical::Orientation,
    ) -> io::Result<crate::radical::Transition> {
        Ok(self
            .table
            .paths
            .exclusive_points(self.table.size)?
            .map_or_else(Default::default, |p| p.orient(direction)))
    }
    #[cfg(feature = "orientation")]
    pub fn restored(&self, output: &mut dyn io::Write) -> io::Result<()> {
        if self.table.size != 0 && !self.points()?.canonical() {
            return Err(invalid());
        }
        crate::contract::Index::write(&self.table, output)
    }
    #[cfg(feature = "directory")]
    pub fn install(
        &mut self,
        plan: crate::radical::placement::directory::Forecast<'_>,
    ) -> io::Result<crate::radical::placement::directory::Receipt> {
        match self.table.paths.exclusive_points(self.table.size)? {
            Some(point) => point.install(plan),
            None => plan.empty(),
        }
    }
    #[cfg(feature = "placement")]
    pub fn exercise(
        &mut self,
        batch: crate::radical::placement::Batch<'_>,
    ) -> io::Result<crate::radical::placement::Outcome> {
        match self.table.paths.exclusive_points(self.table.size)? {
            Some(point) => point.exercise(batch),
            None => batch.empty(),
        }
    }
    #[cfg(test)]
    pub fn table(&self) -> &Staircase {
        &self.table
    }
    #[cfg(feature = "footprint")]
    pub fn check_reads(&self) -> u64 {
        self.checked
    }
    pub fn dimensions(&self) -> [usize; 3] {
        let [s, d] = self.table.terms.shape();
        [self.table.size, s, d]
    }
    #[cfg(feature = "directory")]
    pub fn mapping(&self, slot: usize, backward: bool, w: &mut Work) -> io::Result<usize> {
        if slot >= self.table.size {
            return Err(invalid());
        }
        let pts = self.points()?;
        Ok(if backward {
            pts.posting(slot, w)
        } else {
            pts.local(slot, w)
        })
    }
    fn points(&self) -> io::Result<&super::points::Points> {
        self.table
            .paths
            .point_route(self.table.size)?
            .ok_or_else(invalid)
    }
}
