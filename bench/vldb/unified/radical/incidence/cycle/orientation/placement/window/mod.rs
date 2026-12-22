//! Direction decisions for one supplied, ordered request window.
//! The number of addressable graph edges is absent from the leading
//! term of the planning bound. Only incoming gaps enter the cut.
mod answers;
mod book;
mod demand;
mod groups;
mod program;
#[cfg(test)]
mod tests;

use super::{
    bad, bit, line_count, movement, network, Batch, Column, Mode, Orientation, Outcome, Planning,
    Probe, Shortcuts, State, Table, Transition, Work, STRIDE,
};
use book::Book;
use demand::{Demand, ABSENT};
use groups::{Groups, Limits};
use program::Program;
use std::io;

impl Mode {
    pub fn memoized(self) -> bool {
        matches!(self, Self::Answers | Self::Cache)
    }
    pub fn sparse(self) -> bool {
        self.memoized() || matches!(self, Self::Window | Self::Single | Self::Stay)
    }
}

impl Batch<'_> {
    pub fn workspace(mode: Mode, n: usize, q: usize, repeats: u32) -> io::Result<usize> {
        if usize::BITS != 64
            || n > u32::MAX as usize
            || repeats == 0
            || q > u32::MAX as usize / repeats as usize
        {
            return Err(bad());
        }
        if !mode.sparse() {
            return Batch::ceiling(n, q);
        }
        let trace = q * size_of::<Probe>();
        match mode {
            Mode::Stay => return Ok(trace),
            Mode::Cache => return Ok(trace + 4 * q * usize::from(repeats > 1)),
            Mode::Answers => {
                return Ok(trace
                    + if n <= 1 {
                        0
                    } else {
                        4 * q + Demand::bound(n.min(q))
                    })
            }
            _ => {}
        }
        let cap = Limits::new(n, q, repeats);
        let solve = network::Closure::bound(cap.groups, cap.lines, cap.links);
        Ok(trace + Demand::bound(q.min(n)) + cap.bound() + solve.max(Program::bound(q, &cap)))
    }
    fn compile(&self, index: &Shortcuts, col: &Column, out: &mut Outcome) -> io::Result<Program> {
        let mut roles = Demand::read(self.trace, self.repeats, col.len())?;
        let cap = Limits::new(col.len(), roles.backward(), self.repeats);
        let mut groups = Groups::new(&cap);
        let mut w = Work::default();
        let base = roles.discover(index, col, &mut w, &mut groups);
        let (cut, lines) = groups.solve(&cap, self.mode == Mode::Single);
        let (program, emit, cost) = Program::emit(self.trace, &roles, &groups, &lines, &cut, &cap);
        let trace = size_of_val(self.trace);
        let peak = trace + roles.bytes() + groups.bytes() + lines.bytes() + emit.max(cut.capacity);
        let vectors = 2 * trace as u128
            + roles.traffic()
            + groups.traffic()
            + lines.traffic()
            + cost
            + cut.traffic;
        out.cost.posting = base;
        out.cost.independent = base - cut.separate;
        out.cost.tagged = base - cut.gain;
        out.planning = Planning {
            groups: groups.len(),
            positive: cut.positive,
            forced: cut.forced,
            selected: cut.chosen,
            arcs: cut.arcs,
            searches: cut.searches,
            visits: cut.visits,
            packed: w.read_bytes,
            vectors,
            peak,
        };
        out.peak = peak;
        Ok(program)
    }
    pub(super) fn run_window(
        self,
        index: &Shortcuts,
        state: &State,
        col: &mut Column,
    ) -> io::Result<Outcome> {
        let ceiling = Self::workspace(self.mode, col.len(), self.trace.len(), self.repeats)?;
        let mut out = Outcome {
            mode: self.mode,
            probes: self.trace.len() as u64 * u64::from(self.repeats),
            ..Default::default()
        };
        if self.mode.memoized() {
            self.answers(index, state, col, &mut out)?;
        } else if self.mode == Mode::Stay {
            if !self.trace.is_empty() {
                out.reads = self.visit(index, state, col)?;
            }
            out.cost.posting = out.reads;
            out.peak = size_of_val(self.trace);
        } else {
            let program = self.compile(index, col, &mut out)?;
            out.moves[0] = program.turn(index, col, |_| {});
            let served = program.run(index, col, self.repeats);
            out.moves[1] = program.turn(index, col, |_| {});
            out.reads = served?;
        }
        out.applied = out.reads + out.memo + out.moves.iter().map(movement).sum::<u64>();
        if (!self.mode.memoized() && out.applied != out.cost.get(self.mode)) || out.peak > ceiling {
            return Err(bad());
        }
        Ok(out)
    }
}
