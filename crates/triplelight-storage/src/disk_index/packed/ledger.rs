//! Private measurement branch only. Observe credits on a serial worker.
//! Concurrent queries cannot be reconstructed from independent atomic reads.
use std::{
    cell::RefCell,
    sync::{
        Arc,
        atomic::{AtomicUsize, Ordering},
    },
};

type Counters = [Option<(usize, Arc<AtomicUsize>)>; 6];

struct Row {
    state: &'static str,
    bytes: [usize; 6],
    repeats: u64,
}

impl Row {
    fn report(self) {
        let Self {
            state,
            bytes,
            repeats,
        } = self;
        let [spo, sop, pso, pos, osp, ops] = bytes;
        let total = bytes.iter().sum::<usize>();
        eprintln!(
            "packed_ledger state={state} repeat={repeats} spo={spo} sop={sop} pso={pso} pos={pos} osp={osp} ops={ops} total={total}"
        );
    }
}

struct Ledger {
    counters: Counters,
    pending: Option<Row>,
}

impl Ledger {
    fn sample(&mut self, state: &'static str) {
        let bytes = self.counters.each_ref().map(|c| {
            c.as_ref().map_or(0, |(limit, free)| {
                if state == "capacity" {
                    *limit
                } else {
                    limit - free.load(Ordering::Relaxed)
                }
            })
        });
        if let Some(p) = &mut self.pending
            && p.state == state
            && p.bytes == bytes
        {
            p.repeats += 1;
            return;
        }
        if let Some(previous) = self.pending.replace(Row {
            state,
            bytes,
            repeats: 1,
        }) {
            previous.report();
        }
    }
}

thread_local! {
    static ACTIVE: RefCell<Option<Ledger>> = const { RefCell::new(None) };
}

pub(super) fn sample(state: &'static str) {
    let _ = ACTIVE.try_with(|current| {
        if let Some(log) = current.borrow_mut().as_mut() {
            log.sample(state);
        }
    });
}

pub(super) struct Scope {
    saved: Option<Ledger>,
    terminal: &'static str,
}

impl Scope {
    pub(super) fn begin(counters: Counters) -> Self {
        let mut saved = ACTIVE.with(|c| {
            c.replace(Some(Ledger {
                counters,
                pending: None,
            }))
        });
        if let Some(row) = saved.as_mut().and_then(|log| log.pending.take()) {
            row.report();
        }
        sample("capacity");
        sample("begin");
        Self {
            saved,
            terminal: "unwind",
        }
    }

    pub(super) fn finish(mut self, answer: &std::io::Result<Option<u64>>) {
        self.terminal = match answer {
            Ok(Some(_)) => "complete",
            Ok(None) => "decline",
            Err(_) => "error",
        };
    }
}

impl Drop for Scope {
    fn drop(&mut self) {
        sample(self.terminal);
        let last = ACTIVE.with(|c| c.replace(self.saved.take()));
        if let Some(row) = last.and_then(|l| l.pending) {
            row.report();
        }
    }
}
