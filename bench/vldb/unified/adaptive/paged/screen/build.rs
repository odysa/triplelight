//! The builder retains a single exact union per open directory. A
//! child can discard its alternatives after updating that union.
use super::{budget, guard, radix, split, Entry, Grid, Screen, Triple, FULL, MAX_HEIGHT, SINGLE};
use std::io;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Screening {
    One,
    Axes,
    Joint,
    Best,
}

impl Screening {
    fn tags(self) -> &'static [u8] {
        const TAGS: &[u8] = &[1, 2, 4, 3, 5, 6, 7, 11, 13, 14, 15];
        match self {
            Self::One => &TAGS[..3],
            Self::Axes => &TAGS[..7],
            Self::Joint => &TAGS[7..],
            Self::Best => TAGS,
        }
    }
}

#[derive(Default)]
pub(crate) struct Estimate {
    pub(crate) planned: u64,
    pub(crate) candidates: u64,
    pub(crate) occupied: u64,
    pub(crate) projected: u64,
    pub(crate) records: u64,
    pub(crate) active: u64,
    pub(crate) joint: u64,
    pub(crate) redundant: u64,
    pub(crate) stored: u64,
    pub(crate) expected: u128,
    pub(crate) heap: usize,
}

/// One unary mask for each field, one square for each pair, and a
/// cube. The final format stores exactly one chosen witness.
#[derive(Clone, Copy)]
struct Summary {
    bounds: Entry,
    bits: [u128; 7],
    room: u32,
}

impl Summary {
    fn new(bounds: Entry, h: usize) -> Self {
        Self {
            bounds,
            bits: [0; 7],
            room: budget(bounds, h),
        }
    }

    fn grid(&self, mask: u8) -> Grid {
        Grid::new(self.bounds, mask, radix(mask, self.room))
    }

    fn leaf(bounds: Entry, rows: &[Triple], stats: &mut Estimate) -> Self {
        let mut out = Self::new(bounds, 0);
        for axis in 1u8..8 {
            let grid = out.grid(axis);
            let slot = &mut out.bits[usize::from(axis - 1)];
            for &row in rows {
                *slot |= grid.bit(row);
            }
        }
        stats.occupied += 7 * rows.len() as u64;
        out
    }

    fn include(&mut self, child: &Self, stats: &mut Estimate) {
        debug_assert!(self.room <= child.room);
        for shape in 1u8..8 {
            let i = usize::from(shape - 1);
            let set = child.bits[i];
            let mapped = child.grid(shape).project(&self.grid(shape), set);
            stats.projected += u64::from(set.count_ones());
            self.bits[i] |= mapped;
        }
    }

    /// A range can grow and its budget can shrink. Reproject the
    /// previous union whenever the new bounds require coarser cells.
    fn union(self, earlier: Option<Self>, h: usize, stats: &mut Estimate) -> Self {
        let mut bounds = self.bounds;
        if let Some(old) = earlier {
            bounds.extend(old.bounds.low);
            bounds.extend(old.bounds.high);
        }
        let mut out = Self::new(bounds, h);
        if let Some(old) = earlier {
            if bounds.low == old.bounds.low && bounds.high == old.bounds.high {
                out.bits = old.bits;
            } else {
                out.include(&old, stats);
            }
        }
        out.include(&self, stats);
        out
    }

    fn plan(&self, tag: u8, stats: &mut Estimate) -> Screen {
        let mut option = Screen::new(tag, 0, self.room);
        if tag >= 8 || tag.count_ones() == 1 {
            option.bits = self.bits[usize::from((tag & 7) - 1)];
        } else {
            let mut start = 0;
            for axis in SINGLE {
                if tag & axis == 0 {
                    continue;
                }
                let bits = self.bits[usize::from(axis - 1)];
                let target = Grid::new(self.bounds, axis, option.bins);
                let projected = self.grid(axis).project(&target, bits);
                stats.projected += u64::from(bits.count_ones());
                option.bits |= projected << start;
                start += option.bins;
            }
        }
        option
    }

    fn choose(&self, policy: Screening, stats: &mut Estimate) -> Screen {
        let mut best = Screen::default();
        let mut cost = FULL;
        for &tag in policy.tags() {
            let trial = self.plan(tag, stats);
            let q = trial.cost(self.bounds);
            if q < cost {
                cost = q;
                best = trial;
            }
            stats.candidates += 1;
        }
        stats.planned += 1;
        best
    }
}

pub(in crate::paged) struct Cascade<'a> {
    policy: Screening,
    stats: &'a mut Estimate,
    unions: [Option<Summary>; MAX_HEIGHT],
    ready: Option<Summary>,
}

impl<'a> Cascade<'a> {
    pub(in crate::paged) fn new(policy: Screening, stats: &'a mut Estimate) -> Box<Self> {
        stats.heap = size_of::<Self>();
        Box::new(Self {
            policy,
            stats,
            unions: [None; MAX_HEIGHT],
            ready: None,
        })
    }

    pub(in crate::paged) fn leaf(&mut self, bounds: Entry, rows: &[Triple]) {
        self.ready = Some(Summary::leaf(bounds, rows, self.stats));
    }

    pub(in crate::paged) fn place(&mut self, e: Entry, h: usize) -> io::Result<Entry> {
        if h > MAX_HEIGHT {
            return Ok(e);
        }
        let done = self
            .ready
            .take()
            .ok_or_else(|| io::Error::other("missing subtree summary"))?;
        guard(done.bounds.low == e.low && done.bounds.high == e.high)?;
        if h < MAX_HEIGHT {
            self.unions[h] = Some(done.union(self.unions[h].take(), h + 1, self.stats));
        }
        done.choose(self.policy, self.stats).save(e, h)
    }

    /// A single root can remain unpublished. Only descriptors actually
    /// written to the archive contribute to the serialized totals.
    pub(in crate::paged) fn publish(&mut self, child: Entry, h: usize) -> io::Result<Entry> {
        if h > MAX_HEIGHT {
            return Ok(child);
        }
        let (plain, filter) = split(child, h)?;
        self.stats.records += 1;
        self.stats.active += u64::from(filter.tag != 0);
        self.stats.joint += u64::from(filter.tag >= 8);
        self.stats.redundant += u64::from(super::spare(plain) != 3);
        self.stats.stored += u64::from(filter.size());
        self.stats.expected += u128::from(filter.cost(plain));
        Ok(plain)
    }

    pub(in crate::paged) fn close(&mut self, h: usize) {
        if h < MAX_HEIGHT {
            self.ready = self.unions[h].take();
        }
    }
}

#[cfg(test)]
mod tests;
