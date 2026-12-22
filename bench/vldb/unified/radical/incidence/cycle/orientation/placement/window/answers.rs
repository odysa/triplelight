//! Exact controls for the known-sequence interface. Every answer
//! comes from the permutation. Expected values check only the output.
use super::{bad, Batch, Column, Demand, Mode, Outcome, Shortcuts, State, Table, Work, ABSENT};
use std::io;

impl Batch<'_> {
    fn record(&self, index: &Shortcuts, col: &Column, out: &mut Outcome) -> io::Result<Vec<u32>> {
        let mut roles = Demand::read(self.trace, self.repeats, col.len())?;
        let mut w = Work::default();
        let groups = roles.materialize(index, col, &mut w);
        let mut computed = Table::allocate(self.trace.len());
        for p in self.trace {
            let answer = roles.assigned(p);
            if answer == ABSENT {
                return Err(bad());
            }
            computed.push(answer);
        }
        let plan = &mut out.planning;
        plan.groups = groups;
        plan.packed = w.read_bytes;
        plan.vectors = 2 * size_of_val(self.trace) as u128 + roles.traffic() + computed.traffic();
        plan.peak = size_of_val(self.trace) + roles.bytes() + computed.bytes();
        out.peak = plan.peak;
        Ok(computed.take())
    }

    pub(super) fn answers(
        &self,
        index: &Shortcuts,
        state: &State,
        col: &Column,
        out: &mut Outcome,
    ) -> io::Result<()> {
        out.peak = size_of_val(self.trace);
        if self.trace.is_empty() {
            return Ok(());
        }
        let mut first = 0;
        let answers = if self.mode == Mode::Cache {
            if self.repeats == 1 {
                out.reads = self.visit(index, state, col)?;
                return Ok(());
            }
            let mut answers = Vec::with_capacity(self.trace.len());
            let mut w = Work::default();
            for &p in self.trace {
                answers.push(p.checked(index, state, col, &mut w)?);
            }
            out.reads = w.read_bytes;
            out.peak += answers.capacity() * 4;
            out.memo = answers.len() as u64 * 4;
            first = 1;
            answers
        } else if col.len() == 1 {
            for _ in 0..self.repeats {
                for p in self.trace {
                    if p.source != 0 || p.expected != 0 {
                        return Err(bad());
                    }
                }
            }
            return Ok(());
        } else {
            self.record(index, col, out)?
        };
        for _ in first..self.repeats {
            for (p, &actual) in self.trace.iter().zip(&answers) {
                out.memo += 4;
                if p.expected != actual {
                    return Err(bad());
                }
            }
        }
        Ok(())
    }
}
