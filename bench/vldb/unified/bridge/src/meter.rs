//! Optional, monotone diagnostics. Measurements cover all requests on this
//! bridge, so use a single active query for attributable deltas.
use production::contract::Work;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Totals {
    pub counts: u64,
    pub seeks: u64,
    pub visits: u64,
    pub resumes: u64,
    pub streamed: u64,
    pub pages: u64,
    pub batched: u64,
    pub page_capacity_bytes: u64,
    pub refused_tails: u64,
    pub malformed: u64,
    pub traffic: Work,
}

#[derive(Default)]
pub(crate) struct Meter {
    counts: AtomicU64,
    seeks: AtomicU64,
    visits: AtomicU64,
    resumes: AtomicU64,
    streamed: AtomicU64,
    pages: AtomicU64,
    batched: AtomicU64,
    page_capacity_bytes: AtomicU64,
    refused_tails: AtomicU64,
    malformed: AtomicU64,
    read_bytes: AtomicU64,
    decoded: AtomicU64,
    sorted: AtomicU64,
    buffered: AtomicU64,
}

#[derive(Clone, Copy)]
pub(crate) enum Action {
    Count,
    Seek,
    Visit,
    Resume,
    Window,
}

fn add(counter: &AtomicU64, n: u64) {
    if n != 0 {
        let _ = counter.try_update(Relaxed, Relaxed, |old| Some(old.saturating_add(n)));
    }
}

impl Meter {
    fn apply(&self, call: &Call<'_>) {
        match call.kind {
            Action::Count => add(&self.counts, 1),
            Action::Seek => add(&self.seeks, 1),
            Action::Visit | Action::Resume | Action::Window => add(&self.visits, 1),
        }
        if matches!(call.kind, Action::Resume) {
            add(&self.resumes, 1);
        }
        if matches!(call.kind, Action::Window) {
            add(&self.buffered, call.streamed);
        }
        add(&self.streamed, call.streamed);
        add(&self.read_bytes, call.work.read_bytes);
        add(&self.decoded, call.work.decoded);
        add(&self.sorted, call.work.sorted);
        add(&self.buffered, call.work.buffered);
    }

    pub(crate) fn page(&self, n: usize, bytes: usize) {
        add(&self.pages, 1);
        add(&self.batched, n as u64);
        add(&self.page_capacity_bytes, bytes as u64);
    }

    pub(crate) fn refuse(&self) {
        add(&self.refused_tails, 1);
    }
    pub(crate) fn malformed(&self) {
        add(&self.malformed, 1);
    }

    pub(crate) fn totals(&self) -> Totals {
        Totals {
            counts: self.counts.load(Relaxed),
            seeks: self.seeks.load(Relaxed),
            visits: self.visits.load(Relaxed),
            resumes: self.resumes.load(Relaxed),
            streamed: self.streamed.load(Relaxed),
            pages: self.pages.load(Relaxed),
            batched: self.batched.load(Relaxed),
            page_capacity_bytes: self.page_capacity_bytes.load(Relaxed),
            refused_tails: self.refused_tails.load(Relaxed),
            malformed: self.malformed.load(Relaxed),
            traffic: Work {
                read_bytes: self.read_bytes.load(Relaxed),
                decoded: self.decoded.load(Relaxed),
                sorted: self.sorted.load(Relaxed),
                buffered: self.buffered.load(Relaxed),
            },
        }
    }
}

impl Action {
    /// Scope the report to the operation. Even when cancellation unwinds
    /// the visitor, count its last accepted row and all reported traffic.
    pub(crate) fn observe<T>(
        self,
        meter: Option<&Meter>,
        run: impl FnOnce(&mut Work, &mut dyn FnMut()) -> T,
    ) -> T {
        let mut call = Call {
            meter,
            kind: self,
            work: Work::default(),
            streamed: 0,
        };
        run(&mut call.work, &mut || call.streamed += 1)
    }
}

struct Call<'a> {
    meter: Option<&'a Meter>,
    kind: Action,
    work: Work,
    streamed: u64,
}

impl Drop for Call<'_> {
    fn drop(&mut self) {
        if let Some(meter) = self.meter {
            meter.apply(self);
        }
    }
}
