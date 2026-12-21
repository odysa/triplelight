//! Plan retention and eviction from sizes and ordinals alone. A grant
//! names an interval slot, never a physical page or a memory address.
use super::{ENTRY, Event, PAGE, PAGES, RUNS, invalid};
use std::io;

#[derive(Default, Clone, Copy)]
struct Run {
    first: u32,
    deadline: u32,
    body: u32,
    entries: u32,
    slot: u8,
}

impl Run {
    fn pages(self) -> usize {
        (self.body as usize).div_ceil(PAGE) + (self.entries as usize).div_ceil(PAGE)
    }

    fn extend(self, len: usize) -> Self {
        Self {
            body: self.body + len as u32,
            entries: self.entries + ENTRY as u32,
            ..self
        }
    }
}

pub(super) enum Action {
    Direct,
    Append {
        slot: usize,
        body: usize,
        entries: usize,
    },
    Retire {
        slot: usize,
        first: u32,
        body: usize,
        entries: usize,
    },
}

#[derive(Default)]
pub(super) struct Summary {
    runs: usize,
    direct: usize,
    oversized: usize,
    pressure: usize,
    inserted: usize,
    granted: usize,
    peak_pages: usize,
    peak_active: usize,
}

impl Summary {
    pub(super) fn runs(&self) -> usize {
        self.runs
    }

    pub(super) fn trace(&self, name: &str, metadata: usize) {
        let interval = size_of::<Run>();
        let controller = size_of::<Control>();
        let Self {
            runs,
            direct,
            oversized,
            pressure,
            inserted,
            granted,
            peak_pages,
            peak_active,
        } = self;
        eprintln!(
            "pos_pool scenario={name} page={PAGE} pages={PAGES} intervals={RUNS} interval={interval} controller={controller} metadata={metadata} runs={runs} direct={direct} oversized={oversized} pressure={pressure} inserted={inserted} granted={granted} peak_pages={peak_pages} peak_active={peak_active}"
        );
    }

    pub(super) fn check(&self, writes: usize, granted: usize, inserted: usize) -> io::Result<()> {
        if writes != 2 * self.runs || granted != self.granted || inserted != self.inserted {
            return Err(invalid("pooled POS writer disagrees with allocations"));
        }
        if self.granted * PAGE > self.inserted + 2 * (PAGE - 1) * (self.runs - self.direct) {
            return Err(invalid("excessive POS page fragmentation"));
        }
        Ok(())
    }
}

pub(super) struct Control {
    // Deadline order, nearest last. At most one continuation per event.
    active: [Run; RUNS],
    len: usize,
    live: u128,
    used: usize,
    summary: Summary,
}

impl Control {
    pub(super) fn new() -> Self {
        Self {
            active: [Run::default(); RUNS],
            len: 0,
            live: 0,
            used: 0,
            summary: Summary::default(),
        }
    }

    fn retire(&mut self, run: Run) -> Action {
        self.live &= !(1 << run.slot);
        self.used -= run.pages();
        self.summary.runs += 1;
        Action::Retire {
            slot: usize::from(run.slot),
            first: run.first,
            body: run.body as usize,
            entries: run.entries as usize,
        }
    }

    fn remove(&mut self, at: usize) -> Run {
        let old = self.active[at];
        self.active.copy_within(at + 1..self.len, at);
        self.len -= 1;
        old
    }

    fn retain(&mut self, run: Run) {
        let at = self.active[..self.len].partition_point(|r| r.deadline > run.deadline);
        self.active.copy_within(at..self.len, at + 1);
        self.active[at] = run;
        self.len += 1;
        self.summary.peak_active = self.summary.peak_active.max(self.len);
    }

    pub(super) fn push(
        &mut self,
        frame: Event,
        mut apply: impl FnMut(Action) -> io::Result<()>,
    ) -> io::Result<()> {
        if !(1..=6171).contains(&frame.length) {
            return Err(invalid("unsupported POS page payload"));
        }
        loop {
            let extends = self.len > 0 && self.active[self.len - 1].deadline == frame.arrival;
            if !extends && frame.next.is_none() {
                self.summary.direct += 1;
                self.summary.runs += 1;
                return apply(Action::Direct);
            }
            let mut old = if extends {
                self.active[self.len - 1]
            } else {
                Run {
                    first: frame.id,
                    ..Run::default()
                }
            };
            if old.first + old.entries / ENTRY as u32 != frame.id {
                return Err(invalid("nonconsecutive POS page run"));
            }
            let need = old.extend(frame.length).pages();
            if need > PAGES {
                // Growing the current run would fail even in an empty pool.
                self.summary.oversized += 1;
                let victim = self.remove(self.len - 1);
                apply(self.retire(victim))?;
                continue;
            }
            let extra = need - old.pages();
            if self.used + extra > PAGES || !extends && self.len == RUNS {
                self.summary.pressure += 1;
                let at = (0..self.len)
                    .max_by_key(|&i| (self.active[i].pages(), self.active[i].deadline))
                    .ok_or_else(|| invalid("empty POS eviction queue"))?;
                let victim = self.remove(at);
                apply(self.retire(victim))?;
                continue;
            }
            if extends {
                self.len -= 1;
            } else {
                old.slot = self.live.trailing_ones() as u8;
                self.live |= 1 << old.slot;
            }
            apply(Action::Append {
                slot: usize::from(old.slot),
                body: old.body as usize,
                entries: old.entries as usize,
            })?;
            self.used += extra;
            self.summary.peak_pages = self.summary.peak_pages.max(self.used);
            self.summary.inserted += frame.length + ENTRY;
            self.summary.granted += extra;
            let run = old.extend(frame.length);
            if let Some((deadline, _)) = frame.next {
                self.retain(Run { deadline, ..run });
            } else {
                apply(self.retire(run))?;
            }
            return Ok(());
        }
    }

    pub(super) fn finish(self) -> io::Result<Summary> {
        if self.used != 0 || self.live != 0 || self.len != 0 {
            return Err(invalid("unfinished POS page run"));
        }
        Ok(self.summary)
    }
}
