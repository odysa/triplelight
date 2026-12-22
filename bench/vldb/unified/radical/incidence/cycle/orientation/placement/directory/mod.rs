//! Build a reusable direction map from a histogram only. The next
//! query may be over any slot and does not participate in the cut.
mod cut;
#[cfg(test)]
mod tests;
pub use super::super::compact::Construction;
use super::super::compact::Shape;
use super::{
    bad, bit, line_count, movement, network, quote, Column, Orientation, Planning, Shortcuts,
    State, Table, Transition, Work, LINE_PRICE,
};
use cut::Cut;
use std::io;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Format {
    Posting,
    Subject,
    Dense,
    Forest(usize),
}
impl Format {
    fn shape(self, n: usize) -> io::Result<Option<Shape>> {
        match self {
            Self::Forest(d) => Ok(Some(Shape::new(n, d)?)),
            _ => Ok(None),
        }
    }
    fn optimized(self) -> bool {
        matches!(self, Self::Dense | Self::Forest(_))
    }
}

#[derive(Clone, Copy, Default)]
pub struct Mass {
    pub slot: u32,
    pub forward: u32,
    pub inverse: u32,
}

pub struct Forecast<'a> {
    pub profile: &'a [Mass],
    pub format: Format,
    pub rent: u16,
}

#[derive(Default, Debug)]
pub struct Receipt {
    pub planning: Planning,
    pub conversion: Construction,
    pub first: Transition,
    pub selector: u64,
    pub predicted: Option<u64>,
    pub peak: usize,
    pub resident: usize,
    pub demand: u32,
    rent: u16,
}
impl Receipt {
    /// Includes deployment and restoration. Excludes the cost of
    /// computing the assignment, carried separately in planning.
    pub fn price(&self, reads: u64, last: &Transition) -> u64 {
        movement(&self.first)
            + self.selector
            + self.conversion.traffic
            + reads
            + movement(last)
            + u64::from(self.rent) * self.resident as u64
    }
}

impl Forecast<'_> {
    pub fn workspace(format: Format, n: usize, records: usize) -> io::Result<usize> {
        if usize::BITS != 64 || n > u32::MAX as usize || records > u32::MAX as usize {
            return Err(bad());
        }
        let shape = format.shape(n)?;
        let slots = 8 * n.div_ceil(64);
        let change = slots + 8 * line_count(n).div_ceil(64);
        let trace = records * size_of::<Mass>();
        if !format.optimized() {
            return Ok(trace + if format == Format::Posting { 0 } else { change });
        }
        let plan = 8 * n + slots + Cut::bound(n, shape);
        let (build, resident) = if let Some(tree) = shape {
            let largest = 4 * tree.nodes() + slots;
            (slots + tree.nodes() + largest, largest)
        } else {
            (0, slots)
        };
        Ok(trace
            + plan
                .max(build)
                .max(2 * slots + change)
                .max(resident + change))
    }
    pub(in crate::radical) fn empty(self) -> io::Result<Receipt> {
        Self::workspace(self.format, 0, self.profile.len())?;
        if !self.profile.is_empty() {
            return Err(bad());
        }
        Ok(Receipt {
            predicted: self.format.optimized().then_some(0),
            ..Default::default()
        })
    }
    fn frequencies(&self, n: usize, out: &mut Receipt) -> io::Result<Table<[u32; 2]>> {
        let mut counts = Table::filled(if self.format.optimized() { n } else { 0 }, [0u32; 2]);
        out.planning.vectors = size_of_val(self.profile) as u128;
        out.planning.peak = size_of_val(self.profile);
        for p in self.profile {
            let i = p.slot as usize;
            if i >= n {
                return Err(bad());
            }
            out.demand = out
                .demand
                .checked_add(p.forward)
                .and_then(|t| t.checked_add(p.inverse))
                .ok_or_else(bad)?;
            if self.format.optimized() {
                let [a, b] = counts.get(i);
                counts.set(i, [a + p.forward, b + p.inverse]);
            }
        }
        Ok(counts)
    }
    fn plan(&self, index: &Shortcuts, col: &Column, out: &mut Receipt) -> io::Result<Vec<u64>> {
        let n = col.len();
        let counts = self.frequencies(n, out)?;
        if !self.format.optimized() {
            return Ok(Vec::new());
        }
        let mut problem = Cut::new(n, self.format.shape(n)?, self.rent);
        let mut seen = Table::filled(n.div_ceil(64), 0u64);
        let mut w = Work::default();
        let stats = &mut out.planning;
        for i in 0..n {
            if seen.get(i / 64) & bit(i) != 0 {
                continue;
            }
            let gap = index.segment(col, i, &mut w);
            let path = gap.members();
            let terminal = gap.terminal();
            stats.groups += 1;
            for &x in path {
                seen.set(x / 64, seen.get(x / 64) | bit(x));
            }
            let q = quote::Costs::evaluate(
                index,
                col,
                path,
                terminal,
                |x, y| {
                    let f = counts.get(x)[0];
                    let b = counts.get(y)[1];
                    problem.access(x, f);
                    // The previous mark owns a marked destination. On
                    // an unmarked cycle the last target is the origin.
                    problem.access(if y == terminal { path[0] } else { y }, b);
                    [f, b]
                },
                &mut w,
            );
            if q.direction[0] > q.direction[1] {
                stats.positive += 1;
            }
            problem.group(path, &q);
        }
        stats.vectors += seen.traffic() + counts.traffic();
        stats.packed = w.read_bytes;
        stats.peak += seen.bytes() + counts.bytes();
        let (value, tags) = problem.solve(stats);
        out.predicted = Some(value);
        Ok(tags)
    }

    pub(in crate::radical::incidence) fn install(
        self,
        index: &Shortcuts,
        state: &mut State,
        col: &mut Column,
    ) -> io::Result<Receipt> {
        if state.layout() != Orientation::Posting {
            return Err(bad());
        }
        let n = col.len();
        let limit = Self::workspace(self.format, n, self.profile.len())?;
        let mut out = Receipt {
            rent: self.rent,
            ..Default::default()
        };
        let trace = size_of_val(self.profile);
        let tags = self.plan(index, col, &mut out)?;
        let target = match self.format {
            Format::Posting => Orientation::Posting,
            Format::Subject => Orientation::Subject,
            Format::Dense | Format::Forest(_) => Orientation::Even,
        };
        out.first = index.change(state, col, target, |a| {
            out.selector += 8;
            tags[a / 64] & bit(a) != 0
        });
        let apply = out.first.peak + 8 * tags.capacity();
        drop(tags);
        let conversion = if let Some(shape) = self.format.shape(n)? {
            out.conversion = state.compress(shape);
            out.first.resident + out.conversion.peak
        } else {
            0
        };
        out.resident = state.bytes();
        let leave = out.resident + out.first.scratch;
        out.peak = out
            .planning
            .peak
            .max(trace + apply.max(conversion).max(leave));
        assert!(out.peak <= limit);
        Ok(out)
    }
}
