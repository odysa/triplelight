//! Each pending edge retains one slot until the next logical frame
//! completes. The latest deadline loses on overflow. Suppress an edge
//! when the actual prefix and its successor cannot fit together.
use super::{ENTRY, OVERHEAD, READ_BYTES, invalid};
use std::io;

pub(super) struct Event {
    pub(super) id: u32,
    pub(super) arrival: u32,
    pub(super) length: usize,
    pub(super) next: Option<(u32, usize)>,
}

pub(super) enum Action {
    Direct,
    // Slot, existing body bytes, existing directory bytes.
    Append(usize, usize, usize),
    // Slot, first logical rank, total body bytes, total directory bytes.
    Flush(usize, u32, usize, usize),
}

#[derive(Clone, Copy)]
struct Run {
    page: usize,
    first: u32,
    deadline: u32,
    body: usize,
    directory: usize,
}

const _: () = assert!(size_of::<Run>() <= OVERHEAD);

impl Run {
    fn release(self) -> Action {
        Action::Flush(self.page, self.first, self.body, self.directory)
    }
}

pub(super) struct Queue {
    // At most 32 active entries, latest deadline first.
    active: Vec<Run>,
    taken: u32,
    tracks: usize,
    cap: usize,
    runs: usize,
    cuts: usize,
}

impl Queue {
    pub(super) fn new(tracks: usize) -> Self {
        Self {
            active: Vec::with_capacity(tracks),
            taken: 0,
            tracks,
            cap: READ_BYTES / tracks - OVERHEAD,
            runs: 0,
            cuts: 0,
        }
    }

    pub(super) fn push(
        &mut self,
        event: Event,
        mut apply: impl FnMut(Action) -> io::Result<()>,
    ) -> io::Result<()> {
        let arriving = if self
            .active
            .last()
            .is_some_and(|r| r.deadline == event.arrival)
        {
            let run = self.active.pop().unwrap();
            if event.id as usize != run.first as usize + run.directory / ENTRY {
                return Err(invalid("nonconsecutive POS buffer ranks"));
            }
            Some(run)
        } else {
            None
        };
        let used = arriving.map_or(0, |r| r.body + r.directory) + event.length + ENTRY;
        if used > self.cap {
            return Err(invalid("overflowing POS buffer"));
        }
        let deadline = event.next.and_then(|(time, len)| {
            if used + len + ENTRY <= self.cap {
                Some(time)
            } else {
                self.cuts += 1;
                None
            }
        });
        let mut run = if let Some(run) = arriving {
            run
        } else {
            if deadline.is_none_or(|time| {
                self.active.len() == self.tracks && self.active[0].deadline <= time
            }) {
                self.runs += 1;
                return apply(Action::Direct);
            }
            let page = if self.active.len() == self.tracks {
                let victim = self.active.remove(0);
                apply(victim.release())?;
                self.runs += 1;
                victim.page
            } else {
                let page = self.taken.trailing_ones() as usize;
                self.taken |= 1 << page;
                page
            };
            Run {
                page,
                first: event.id,
                deadline: 0,
                body: 0,
                directory: 0,
            }
        };
        apply(Action::Append(run.page, run.body, run.directory))?;
        run.body += event.length;
        run.directory += ENTRY;
        if let Some(deadline) = deadline {
            run.deadline = deadline;
            let at = self.active.partition_point(|r| r.deadline > deadline);
            self.active.insert(at, run);
        } else {
            apply(run.release())?;
            self.runs += 1;
            self.taken &= !(1 << run.page);
        }
        Ok(())
    }

    pub(super) fn finish(self) -> io::Result<(usize, usize)> {
        if self.taken != 0 || !self.active.is_empty() {
            return Err(invalid("unflushed POS buffer"));
        }
        Ok((self.runs, self.cuts))
    }
}
