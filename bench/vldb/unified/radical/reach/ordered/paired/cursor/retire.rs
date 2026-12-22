//! Retire a whole endpoint clock once its last partner has been served.
//! Its head→rank directory is then dead and can double as a compact
//! predecessor dictionary. No hash table, recursion or separate remap.
use super::{Budget, Cursor, Failure, Log, Meeting, Step, Trace, NIL};

#[derive(Debug, Default)]
pub struct Retirement {
    pub backward: bool,
    /// Largest live discovery sequence, including seeds.
    pub longest: usize,
    /// Entries cleared before starting another active class.
    pub cleared: u64,
    /// Number of nonseed steps exported exactly once.
    pub links: u64,
    /// Number of retained synthetic seed sentinels.
    pub roots: u64,
    /// Representative checks, one per positive pair and per retained link.
    pub probes: u64,
}

impl Cursor<'_> {
    /// Position values below Q are live ranks. Once all class pairs
    /// are done they may be relabeled by Q + representative. All heads
    /// have valid entries whenever there was any positive-depth visit.
    fn representative(&self, i: usize, bill: &mut Retirement) -> Option<usize> {
        bill.probes += 1;
        let v = self.queue.at(i);
        if v.depth == 0 {
            return Some(0);
        }
        let stored = self.position.as_ref().unwrap().read(v.head);
        debug_assert_ne!(stored, NIL);
        stored.checked_sub(self.queue.len())
    }

    fn keep(
        &mut self,
        start: usize,
        out: &mut Trace,
        budget: &mut Budget,
        bill: &mut Retirement,
    ) -> Result<usize, Failure> {
        if let Some(prior) = self.representative(start, bill) {
            return Ok(if prior == 0 { NIL } else { prior });
        }
        if out.0.len() == 0 {
            out.0.push(
                Step {
                    parent: NIL,
                    via: 0,
                },
                budget,
            )?;
            bill.roots += 1;
        }
        let mut i = start;
        let first = out.0.len();
        loop {
            let step = self.trace.as_ref().unwrap().0.at(i);
            let h = self.queue.at(i).head;
            let rank = out.0.len();
            self.position
                .as_mut()
                .unwrap()
                .replace(h, self.queue.len() + rank);
            budget.overwrite(1);
            bill.links += 1;
            let prior = self.representative(step.parent, bill);
            // An unseen ancestor gets the immediately following slot.
            // A prior chain may point to a lower rank. Both correspond
            // to decreasing ORIGINAL discovery order.
            out.0.push(
                Step {
                    via: step.via,
                    parent: prior.unwrap_or(rank + 1),
                },
                budget,
            )?;
            if prior.is_some() {
                break;
            }
            i = step.parent;
        }
        Ok(first)
    }

    pub fn retire<'s>(
        &mut self,
        wins: impl Iterator<Item = &'s mut Meeting>,
        budget: &mut Budget,
        bill: &mut Retirement,
    ) -> Result<Trace, Failure> {
        let mut out = Trace(Log::new(true));
        for win in wins {
            let slot = if self.backward {
                &mut win.right
            } else {
                &mut win.left
            };
            *slot = self.keep(*slot, &mut out, budget, bill)?;
        }
        Ok(out)
    }

    pub fn restart(
        &mut self,
        heads: &[usize],
        budget: &mut Budget,
        bill: &mut Retirement,
    ) -> Result<(), Failure> {
        if let Some(index) = &mut self.position {
            for v in self.queue.iter() {
                index.replace(v.head, NIL);
            }
            budget.overwrite(self.queue.len());
            bill.cleared += self.queue.len() as u64;
        }
        self.queue.clear();
        if let Some(trace) = &mut self.trace {
            trace.0.clear();
        }
        self.next = 0;
        self.largest = 0;
        self.seed_queue(heads, budget)
    }
}
