//! Read the two endpoint encodings as one unit. Ordinary labels
//! leave the matrix to its usual reader. Occurrences can instead
//! produce ordered margins using only their peer's run boundaries.
mod merge;
mod select;
use super::{
    axis::{Column, Occurrences},
    guard, Axis, Endpoints, Input, Work,
};
use merge::Merge;
pub(crate) use merge::RunOrder;
pub(crate) use select::Traversal;
pub(in crate::adaptive) use select::{Cursor, Ordered, Window};
use std::io;

#[derive(Default)]
pub(crate) struct Natural {
    pub(crate) parts: u64,
    pub(crate) events: u64,
    pub(crate) peer_rows: u64,
    pub(crate) target_rows: u64,
    pub(crate) ignored: u64,
    pub(crate) lists: u64,
    pub(crate) runs: u64,
    pub(crate) active_runs: u64,
    pub(crate) refills: u64,
    pub(crate) keys: u64,
    pub(crate) matches: u64,
    pub(crate) duels: u64,
    pub(crate) packed_reads: u64,
    pub(crate) cache_reads: u64,
    pub(crate) peak_bytes: u64,
}

struct Bound {
    major: usize,
    peer: Axis,
    values: Occurrences,
}

enum Columns {
    Labels([Axis; 2]),
    Bound(Bound),
}

impl Columns {
    fn read(src: &mut Input, n: usize) -> io::Result<Self> {
        Ok(match [Column::read(src, n)?, Column::read(src, n)?] {
            [Column::Labels(a), Column::Labels(b)] => Self::Labels([a, b]),
            [Column::Labels(peer), Column::Events(values)] => Self::Bound(Bound {
                major: 0,
                peer,
                values,
            }),
            [Column::Events(values), Column::Labels(peer)] => Self::Bound(Bound {
                major: 1,
                peer,
                values,
            }),
            _ => {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidData,
                    "two occurrence axes",
                ))
            }
        })
    }
}

impl Endpoints {
    /// Read both axes together. The supplied parser consumes the matrix
    /// tag and run boundaries only when occurrences carry the relation.
    /// Otherwise the ordinary matrix body remains for the caller.
    pub(in crate::adaptive) fn margins<'a, I: ExactSizeIterator<Item = bool>>(
        src: &mut Input<'a>,
        n: usize,
        selected: [Option<usize>; 2],
        out: &mut [Vec<(u64, u64)>; 2],
        work: &mut Work,
        stats: &mut Natural,
        boundaries: impl FnOnce(&mut Input<'a>, usize, usize, &mut Work) -> io::Result<I>,
    ) -> io::Result<Option<[Axis; 2]>> {
        let view = match Columns::read(src, n)? {
            Columns::Labels(axes) => return Ok(Some(axes)),
            Columns::Bound(view) => view,
        };
        let ends = boundaries(src, view.major, view.peer.len(), work)?;
        guard(ends.len() == n)?;
        view.reduce(ends, selected, out, work, stats)?;
        Ok(None)
    }
}

impl Bound {
    fn reduce(
        self,
        ends: impl ExactSizeIterator<Item = bool>,
        selected: [Option<usize>; 2],
        out: &mut [Vec<(u64, u64)>; 2],
        work: &mut Work,
        stats: &mut Natural,
    ) -> io::Result<()> {
        let Self {
            major,
            peer,
            values,
        } = self;
        let n = ends.len();
        let owner = selected[major];
        let carrier = selected[1 - major];
        let mut labels = owner.map(|_| peer.sweep(work));
        let mut mass = 0;
        let mut merge = Merge::default();
        let mut packed = Work::default();
        let before = stats.cache_reads;
        let (base, owners) = values.validated(ends, &mut packed, |slot| {
            if slot.fresh {
                stats.runs += 1;
                if carrier.is_some() {
                    merge.start(slot.index, n, slot.value);
                }
            }
            mass += 1;
            if slot.end {
                if let (Some(k), Some(ids)) = (owner, labels.as_mut()) {
                    out[k].push((ids.next().unwrap(), mass));
                }
                mass = 0;
            }
            Ok(())
        })?;
        guard(owners == peer.len())?;
        stats.parts += 1;
        stats.events += n as u64;
        stats.lists += peer.len() as u64;
        stats.peer_rows += n as u64 * u64::from(owner.is_some());
        stats.ignored += n as u64 * u64::from(owner.is_none() && carrier.is_none());
        if let Some(k) = carrier {
            stats.target_rows += n as u64;
            merge.finish(&values, base, &mut out[k], &mut packed, stats)?;
        }
        stats.packed_reads += packed.read_bytes;
        work.read_bytes += packed.read_bytes + (stats.cache_reads - before);
        work.sorted += packed.sorted;
        work.buffered += packed.buffered;
        Ok(())
    }
}
