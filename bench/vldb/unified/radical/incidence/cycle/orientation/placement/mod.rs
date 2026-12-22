//! Plan one charged excursion from and back to the canonical point
//! layout. Multiplicity predicts work, while execution retains the
//! original probe order and checks every logical answer.
#[cfg(feature = "directory")]
pub mod directory;
mod network;
mod quote;
mod table;
mod window;
use super::{bit, Column, Orientation, Shortcuts, State, Transition, Work, STRIDE};
use std::io;
use table::Table;

const LINE_PRICE: u64 = 16 + 128;

#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    #[default]
    Posting,
    Subject,
    Tagged,
    Independent,
    Best,
    Window,
    Single,
    Stay,
    Answers,
    Cache,
}

/// Select exactly one operator's post-open workspace. All operators
/// share the point reader's checked opening and exclusive private image.
pub enum Workload {
    Trace {
        mode: Mode,
        repeats: u32,
    },
    #[cfg(feature = "directory")]
    Forecast(directory::Format),
}
impl Workload {
    pub(in crate::radical) fn workspace(self, n: usize, records: usize) -> io::Result<usize> {
        match self {
            Self::Trace { mode, repeats } => Batch::workspace(mode, n, records, repeats),
            #[cfg(feature = "directory")]
            Self::Forecast(format) => directory::Forecast::workspace(format, n, records),
        }
    }
}

/// A typed lookup and a reference target. For forward probes the
/// source is a posting slot. For backward probes it is a local slot.
#[derive(Clone, Copy)]
pub struct Probe {
    pub source: u32,
    pub expected: u32,
    pub backward: bool,
}

#[derive(Default, Debug)]
pub struct Cost {
    pub posting: u64,
    pub subject: u64,
    pub tagged: u64,
    pub independent: u64,
}
impl Cost {
    fn best(&self) -> Mode {
        if self.posting <= self.subject.min(self.tagged) {
            Mode::Posting
        } else if self.subject <= self.tagged {
            Mode::Subject
        } else {
            Mode::Tagged
        }
    }
    fn get(&self, mode: Mode) -> u64 {
        match mode {
            Mode::Posting | Mode::Stay => self.posting,
            Mode::Subject => self.subject,
            Mode::Tagged | Mode::Window => self.tagged,
            Mode::Independent | Mode::Single => self.independent,
            Mode::Best | Mode::Cache | Mode::Answers => unreachable!("no reversal quote"),
        }
    }
}

#[derive(Default, Debug)]
pub struct Planning {
    pub groups: usize,
    pub positive: usize,
    pub forced: usize,
    pub selected: usize,
    pub arcs: usize,
    pub searches: u64,
    pub visits: u128,
    pub packed: u64,
    pub vectors: u128,
    pub peak: usize,
}

#[derive(Default, Debug)]
pub struct Outcome {
    pub mode: Mode,
    pub cost: Cost,
    pub planning: Planning,
    pub moves: [Transition; 2],
    pub selector: u64,
    pub memo: u64,
    pub probes: u64,
    pub reads: u64,
    pub applied: u64,
    pub peak: usize,
}

pub struct Batch<'a> {
    pub trace: &'a [Probe],
    pub repeats: u32,
    pub mode: Mode,
}

fn bad() -> io::Error {
    io::Error::new(
        io::ErrorKind::InvalidData,
        "invalid orientation trace or price",
    )
}

fn line_count(n: usize) -> usize {
    (n * (usize::BITS - n.saturating_sub(1).leading_zeros()) as usize).div_ceil(512)
}

fn movement(t: &Transition) -> u64 {
    t.reads
        + t.writes
        + t.tag_reads
        + t.tag_writes
        + t.scratch_reads
        + t.scratch_writes
        + 64 * (t.lines + t.tag_lines)
}

impl Probe {
    fn checked(
        self,
        index: &Shortcuts,
        state: &State,
        col: &Column,
        w: &mut Work,
    ) -> io::Result<u32> {
        let x = self.source as usize;
        if x >= col.len() {
            return Err(bad());
        }
        let found = if self.backward {
            index.incoming(state, col, x, w)
        } else {
            index.outgoing(state, col, x, w)
        };
        if found != self.expected as usize {
            return Err(bad());
        }
        Ok(found as u32)
    }
}

impl Batch<'_> {
    /// Maximum live vector bytes, beyond storage and the fixed reserve.
    /// Opening, optimization and movement are separate phases.
    pub fn ceiling(n: usize, q: usize) -> io::Result<usize> {
        if n > u32::MAX as usize || q > u32::MAX as usize || usize::BITS != 64 {
            return Err(bad());
        }
        let lines = line_count(n);
        let w = 8 * n.div_ceil(64);
        let scratch = w + 8 * lines.div_ceil(64);
        let optimize = scratch + 8 * n + network::Closure::ceiling(n, lines);
        let apply = 2 * w + scratch;
        Ok(q * size_of::<Probe>() + optimize.max(apply))
    }

    pub(in crate::radical) fn empty(self) -> io::Result<Outcome> {
        if !self.trace.is_empty() || self.repeats == 0 {
            return Err(bad());
        }
        let mode = if self.mode == Mode::Best {
            Mode::Posting
        } else {
            self.mode
        };
        Ok(Outcome {
            mode,
            ..Default::default()
        })
    }
    fn frequency(&self, n: usize) -> io::Result<Table<[u32; 2]>> {
        if self.repeats == 0 || self.trace.len() > u32::MAX as usize / self.repeats as usize {
            return Err(bad());
        }
        let mut counts = Table::filled(n, [0u32; 2]);
        for r in self.trace {
            let i = r.source as usize;
            if i >= n || r.expected as usize >= n {
                return Err(bad());
            }
            let mut row = counts.get(i);
            row[usize::from(r.backward)] += self.repeats;
            counts.set(i, row);
        }
        Ok(counts)
    }

    fn plan(&self, index: &Shortcuts, col: &Column, out: &mut Outcome) -> io::Result<Vec<u64>> {
        let n = col.len();
        let mut seen = Table::filled(n.div_ceil(64), 0u64);
        let mut dirty = Table::filled(line_count(n).div_ceil(64), 0u64);
        let mut closure = network::Closure::new(n, line_count(n));
        let counts = self.frequency(n)?;
        let init = seen.bytes() + dirty.bytes();
        let common = 2 * (24 * n + init) as u64;
        let mut w = Work::default();
        let q = &mut out.cost;
        let mut stats = Planning::default();
        q.subject = common;
        q.tagged = common + seen.bytes() as u64 + 64 * seen.bytes().div_ceil(64) as u64;
        for a in 0..n {
            if seen.get(a / 64) & bit(a) != 0 {
                continue;
            }
            let group = index.segment(col, a, &mut w);
            let members = group.members();
            stats.groups += 1;
            for &x in members {
                seen.set(x / 64, seen.get(x / 64) | bit(x));
            }
            let price = quote::Costs::evaluate(
                index,
                col,
                members,
                group.terminal(),
                |x, y| [counts.get(x)[0], counts.get(y)[1]],
                &mut w,
            );
            q.posting += price.posting;
            q.subject += price.subject;
            q.tagged += price.tagged + 8; // one choice word per gap at application
            for &line in price.lines() {
                let old = dirty.get(line / 64);
                if old & bit(line) == 0 {
                    dirty.set(line / 64, old | bit(line));
                    q.subject += LINE_PRICE;
                }
            }
            closure.offer(members[0], price.gain, price.lines());
        }
        let cut = closure.solve(self.mode == Mode::Independent);
        q.independent = q.tagged - cut.separate;
        q.tagged -= cut.gain;
        stats.positive = cut.positive;
        stats.forced = cut.forced;
        stats.selected = cut.chosen;
        stats.arcs = cut.arcs;
        stats.searches = cut.searches;
        stats.visits = cut.visits;
        stats.packed = w.read_bytes;
        stats.vectors = seen.traffic()
            + dirty.traffic()
            + counts.traffic()
            + cut.traffic
            + size_of_val(self.trace) as u128;
        stats.peak = size_of_val(self.trace) + init + counts.bytes() + cut.capacity;
        out.planning = stats;
        Ok(cut.tags)
    }

    fn visit(&self, index: &Shortcuts, state: &State, col: &Column) -> io::Result<u64> {
        let mut w = Work::default();
        for _ in 0..self.repeats {
            for probe in self.trace {
                probe.checked(index, state, col, &mut w)?;
            }
        }
        Ok(w.read_bytes)
    }

    pub(in crate::radical::incidence) fn execute(
        self,
        index: &Shortcuts,
        state: &mut State,
        col: &mut Column,
    ) -> io::Result<Outcome> {
        if state.layout() != Orientation::Posting {
            return Err(bad());
        }
        if self.mode.sparse() {
            return self.run_window(index, state, col);
        }
        let mut out = Outcome::default();
        let tags = self.plan(index, col, &mut out)?;
        out.mode = if self.mode == Mode::Best {
            out.cost.best()
        } else {
            self.mode
        };
        let target = match out.mode {
            Mode::Posting => Orientation::Posting,
            Mode::Subject => Orientation::Subject,
            Mode::Independent | Mode::Tagged => Orientation::Even,
            _ => unreachable!("selection already made"),
        };
        out.moves[0] = index.change(state, col, target, |a| {
            out.selector += 8;
            tags[a / 64] & bit(a) != 0
        });
        let serving = self.visit(index, state, col);
        // Restore even when an answer did not match its supplied witness.
        out.moves[1] = index.orient(state, col, Orientation::Posting);
        out.reads = serving?;
        out.probes = self.trace.len() as u64 * u64::from(self.repeats);
        out.applied = out.selector + out.reads + out.moves.iter().map(movement).sum::<u64>();
        let turn = out.moves[0].peak.max(out.moves[1].peak);
        out.peak = out
            .planning
            .peak
            .max(size_of_val(self.trace) + tags.capacity() * 8 + turn);
        if out.applied != out.cost.get(out.mode)
            || out.peak > Self::ceiling(col.len(), self.trace.len())?
        {
            return Err(bad());
        }
        Ok(out)
    }
}

#[cfg(test)]
mod tests;
