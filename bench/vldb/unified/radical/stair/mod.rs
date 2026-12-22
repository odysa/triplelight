//! A separate single-payload grammar of vertex-disjoint staircases.
//! Coordinates are subject ranks and (predicate, object) ranks. One
//! chain order supports ordered stabbing on either axis.
mod access;
mod bits;
mod chains;
mod cover;
#[cfg(any(test, feature = "stair-frontier"))]
mod enumerate;
mod events;
mod native;
mod points;
pub(super) use native::PointSections;
pub use native::{PointIndex, Sweep};
mod terms;

use super::{
    packed::{invalid, Body, Column, Image},
    partition, CycleCheck, PredicateMode, Predicates, Tail,
};
use crate::contract::{Index, Order, Size, Triple, Work};
use chains::Chains;
pub use chains::Navigation;
pub use cover::{Balance, Method, Report};
pub use points::Breaks;
use std::io;
use terms::Terms;

pub struct Staircase {
    terms: Terms,
    paths: Chains,
    size: usize,
}

impl Staircase {
    pub fn assemble(rows: &[Triple], method: Method, navigation: Navigation) -> (Self, Report) {
        let (terms, cells) = Terms::build(rows);
        assert!(usize::BITS == 64 && cells.len() <= u32::MAX as usize);
        let (paths, bill) = Chains::build(&cells, method, navigation);
        (
            Self {
                terms,
                paths,
                size: cells.len(),
            },
            bill,
        )
    }

    /// Minimize residual cells + toll * paths, retaining ties as paths.
    /// The positive integer toll is an explicit model parameter.
    pub fn priced(rows: &[Triple], toll: u8, navigation: Navigation) -> (Self, Balance) {
        let (terms, cells) = Terms::build(rows);
        assert!(usize::BITS == 64 && cells.len() <= u32::MAX as usize);
        let (paths, bill) = Chains::priced(&cells, terms.shape(), toll, navigation);
        (
            Self {
                terms,
                paths,
                size: cells.len(),
            },
            bill,
        )
    }
    /// Force every cell into slot order using the same term catalog.
    pub fn points(rows: &[Triple], navigation: Navigation) -> Self {
        let (terms, cells) = Terms::build(rows);
        let size = cells.len();
        assert!(usize::BITS == 64 && size <= u32::MAX as usize);
        let paths = Chains::unsplit(cells, terms.shape(), navigation);
        Self { terms, paths, size }
    }
    /// Disjoint image charges for residual routing and both directories.
    pub fn residual_size(&self) -> [Size; 2] {
        self.paths.residual()
    }

    /// Each valid ordered partition is emitted with both navigation
    /// methods. The exhaustive coordinate search is independent of
    /// either image encoding and is limited to twelve cells.
    #[cfg(any(test, feature = "stair-frontier"))]
    pub fn variants(rows: &[Triple], report: &mut dyn FnMut(&Self)) -> usize {
        let (_, cells) = Terms::build(rows);
        2 * enumerate::orders(&cells, &mut |ordered| {
            for nav in [Navigation::Scan, Navigation::Sweep] {
                let mut build = chains::Builder::default();
                for path in ordered {
                    build.path(path);
                }
                let (terms, _) = Terms::build(rows);
                report(&Self {
                    terms,
                    paths: build.finish(nav),
                    size: cells.len(),
                });
            }
        })
    }

    pub fn chains(&self) -> usize {
        self.paths.len()
    }

    pub fn navigation(&self) -> Navigation {
        self.paths.mode()
    }

    fn body(&self) -> Body<'_> {
        let mut body = Body::default();
        self.terms.register(&mut body);
        self.paths.register(&mut body);
        body
    }

    pub fn term_size(&self) -> Size {
        let mut b = Body::default();
        self.terms.register(&mut b);
        b.size()
    }

    #[cfg(feature = "footprint")]
    pub fn footprint<R>(&self, read: impl FnOnce(&mut Work) -> R) -> (R, Work, super::Lines) {
        self.body().inspect(16, read)
    }

    #[cfg(feature = "footprint")]
    pub fn cache_model<R>(
        &self,
        read: impl FnOnce(&mut Work) -> R,
    ) -> (R, Work, [super::diagnostics::cache::Counts; 4]) {
        self.body().trace(16, read)
    }

    #[cfg(feature = "footprint")]
    pub fn open_measured(input: &[u8]) -> io::Result<(Self, u64)> {
        let (db, reads) = super::diagnostics::count(|| Self::checked(input, &mut Work::default()));
        Ok((db?, reads))
    }

    /// Validate against the physical order and independently regenerate
    /// the event matrices. The caller charges this separately from queries.
    pub fn checked(input: &[u8], w: &mut Work) -> io::Result<Self> {
        Self::read(input, w, None)
    }
    /// Check both residual projections by scanning the direct slots.
    pub fn direct(input: &[u8], w: &mut Work) -> io::Result<(Self, Breaks)> {
        let mut stats = Breaks::default();
        let db = Self::read(input, w, Some(&mut stats))?;
        Ok((db, stats))
    }
    #[cfg(feature = "footprint")]
    pub fn direct_measured(input: &[u8]) -> io::Result<(Self, Breaks, u64)> {
        let (pair, reads) = super::diagnostics::count(|| Self::direct(input, &mut Work::default()));
        let (db, stats) = pair?;
        Ok((db, stats, reads))
    }
    fn read(mut input: &[u8], w: &mut Work, direct: Option<&mut Breaks>) -> io::Result<Self> {
        let len = input.len() as u64;
        Self::decode(Image::new(&mut input, len), w, direct, None)
    }
    fn decode(
        mut image: Image<'_>,
        w: &mut Work,
        direct: Option<&mut Breaks>,
        limits: Option<[usize; 3]>,
    ) -> io::Result<Self> {
        let [b'T', b'L', b'S', b'T', b'0', b'1', marker, navigation] = image.fixed()? else {
            return Err(invalid());
        };
        let n = image.integer()?;
        if usize::BITS != 64 || n > u32::MAX as u64 {
            return Err(invalid());
        }
        let size = n as usize;
        let [rows, subjects, keys] = limits.unwrap_or([usize::MAX; 3]);
        if size > rows || (limits.is_some() && navigation != 1 && navigation & !40 != 3) {
            return Err(invalid());
        }
        let terms = Terms::read(&mut image, marker, size)?;
        let shape = terms.validate(size, w, keys)?;
        if shape[0] > subjects {
            return Err(invalid());
        }
        let check = if limits.is_some() {
            CycleCheck::Walk
        } else {
            CycleCheck::Rebuild
        };
        let paths = Chains::read(&mut image, navigation, shape, size, w, check)?;
        if limits.is_some() {
            paths.point_route(size)?;
        }
        image.finish()?;
        paths.validate(size, shape, w, direct)?;
        Ok(Self { terms, paths, size })
    }
}

impl Index for Staircase {
    const NAME: &'static str = "radical-staircase";
    const METERED: bool = true;
    fn build(rows: &[Triple]) -> Self {
        Self::assemble(rows, Method::Exact, Navigation::Sweep).0
    }
    fn size(&self) -> Size {
        let mut size = self.body().size();
        size.framing += 16;
        size
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        native::header(out, self.terms.marker(), self.paths.flags(), self.size)?;
        self.body().write(out)
    }
    fn open(bytes: &[u8]) -> io::Result<Self> {
        Self::checked(bytes, &mut Work::default())
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        self.ordered(order, prefix, lo, hi, w, emit)
    }
    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        self.prefix_count(order, prefix, w)
    }
    fn intersect(&self, left: Tail, right: Tail, w: &mut Work, emit: &mut dyn FnMut(u64) -> bool) {
        self.overlap(left, right, w, Some(emit));
    }
    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.overlap(left, right, w, None)
    }
}

#[cfg(test)]
mod tests;
