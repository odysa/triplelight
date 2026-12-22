//! Query-local ski rental at retained rows or callbacks. Only immutable
//! object work contributes to the buy threshold. The caller keeps its
//! source position and any detached-column merge heads across the switch.
use super::{Bands, Space, Work};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(in super::super::super) enum Purchase {
    #[default]
    Off,
    Eager,
    Match,
    Quarter,
    Callback,
    Cautious,
}

impl Purchase {
    pub(in super::super::super) fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "off" => Self::Off,
            "eager" => Self::Eager,
            "match" => Self::Match,
            "quarter" => Self::Quarter,
            "callback" => Self::Callback,
            "callback-quarter" => Self::Cautious,
            _ => return None,
        })
    }

    fn partial(self) -> bool {
        matches!(self, Self::Callback | Self::Cautious)
    }

    fn threshold(self, quote: u64) -> u64 {
        match self {
            Self::Off => u64::MAX,
            Self::Eager => 0,
            Self::Match | Self::Callback => quote,
            Self::Quarter | Self::Cautious => 4 * quote,
        }
    }

    pub(in super::super::super) fn configured() -> Self {
        std::env::var("TL_SUCCINCT_REPORT")
            .ok()
            .as_deref()
            .and_then(Self::parse)
            .unwrap_or_default()
    }
}

#[derive(Clone, Copy, Default)]
pub(in super::super) struct Quote {
    pub(in super::super) reads: u64,
    pub(in super::super) peak: usize,
    pub(in super::super) held: usize,
    pub(in super::super) edges: usize,
}

pub(in super::super) struct Report {
    values: Vec<u32>,
    cuts: Vec<u32>,
}

impl Report {
    pub(in super::super) fn new(values: Vec<u32>, cuts: Vec<u32>) -> Self {
        Self { values, cuts }
    }
    fn row(&self, r: usize) -> &[u32] {
        if self.cuts.is_empty() {
            &self.values[r..=r]
        } else {
            &self.values[self.cuts[r] as usize..self.cuts[r + 1] as usize]
        }
    }

    fn bytes(&self) -> usize {
        4 * (self.values.capacity() + self.cuts.capacity())
    }
}

/// No mutable references into the source or heap are held while
/// the scalar reader or its callback executes.
#[derive(Default)]
struct Rental {
    start: u64,
    outside: u64,
    last: u64,
    accepted: usize,
    paused: bool,
}

#[derive(Default)]
pub(super) struct Buyer {
    quote: Quote,
    policy: Purchase,
    complete: Option<Report>,
    reads: u64,
    spent: u64,
    largest: u64,
    billed: u64,
    rows: u64,
    delivered: u64,
    denied: bool,
    outstanding: u64,
    current: Rental,
    events: [u64; 4],
}

impl Space {
    pub(in super::super) fn license(&mut self, index: &Bands, policy: Purchase) {
        if policy != Purchase::Off {
            self.buyer.policy = policy;
            self.buyer.quote = index.report_quote();
        }
    }

    pub(in super::super) fn receipt(&self) -> [u64; 12] {
        let b = &self.buyer;
        let q = b.quote;
        [
            q.reads,
            b.reads,
            b.spent,
            b.largest,
            q.peak as u64,
            q.held as u64,
            q.edges as u64,
            b.rows,
            b.delivered,
            u64::from(b.denied),
            b.outstanding,
            b.billed,
        ]
    }

    pub(in super::super) fn licensed(&self) -> bool {
        self.buyer.policy != Purchase::Off
    }

    pub(in super::super) fn events(&self) -> [u64; 4] {
        self.buyer.events
    }

    /// An external stop always wins. When interruption is internal,
    /// the returned false asks the retained reader to unwind only.
    /// No scratch can grow on that path. It can only be returned.
    pub(in super::super) fn after(
        &mut self,
        before: u64,
        w: &Work,
        result: Option<bool>,
    ) -> Option<bool> {
        if !self.licensed() {
            return result;
        }
        let room = self.window_bytes();
        let b = &mut self.buyer;
        let r = &mut b.current;
        r.outside += w.read_bytes - before;
        if !b.policy.partial() {
            return result;
        }
        b.events[0] += 1;
        b.events[1] += u64::from(result.is_some());
        b.largest = b.largest.max(before - r.last);
        r.last = w.read_bytes;
        if result != Some(true) || b.denied {
            return result;
        }
        r.accepted += 1;
        let spent = b.spent + (w.read_bytes - r.start - r.outside);
        if spent < b.policy.threshold(b.quote.reads) {
            return result;
        }
        if b.quote.peak > room {
            b.denied = true;
            return result;
        }
        r.paused = true;
        Some(false)
    }

    pub(in super::super) fn settle(
        &mut self,
        index: &Bands,
        row: usize,
        w: &mut Work,
        more: bool,
        emit: &mut dyn FnMut(usize, &mut Work) -> Option<bool>,
    ) -> bool {
        let b = &mut self.buyer;
        let r = &b.current;
        let reads = w.read_bytes - r.start - r.outside;
        b.spent += reads;
        let gap = if b.policy.partial() {
            b.events[3] = b.events[3].max(reads);
            w.read_bytes - r.last
        } else {
            reads
        };
        b.largest = b.largest.max(gap);
        if !r.paused {
            b.billed += 1;
            return more;
        }
        debug_assert!(!more && r.accepted > 0);
        debug_assert_eq!(gap, 0);
        let skip = r.accepted;
        b.events[2] = skip as u64;
        self.buy(index, w);
        self.deliver(row, skip, w, emit)
            .expect("reserved callback completion")
    }

    fn buy(&mut self, index: &Bands, w: &mut Work) {
        let b = &self.buyer;
        let q = b.quote;
        if b.policy == Purchase::Off || b.spent < b.policy.threshold(q.reads) || b.denied {
            return;
        }
        if q.peak > self.window_bytes() || !self.permit(q.peak) {
            self.buyer.denied = true;
            return;
        }
        let start = w.read_bytes;
        let result = index.buy_report(w);
        let reads = w.read_bytes - start;
        assert!(reads <= q.reads);
        assert_eq!(q.held, result.bytes());
        self.give_back(q.peak - q.held);
        self.buyer.complete = Some(result);
        self.buyer.reads = reads;
        self.buyer.outstanding = self.count.loaded - self.count.consumed;
    }

    /// Some indicates a purchased row. A lower detached label can
    /// interrupt before the current retained label reaches the sink.
    pub(in super::super) fn report(
        &mut self,
        index: &Bands,
        row: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> Option<bool>,
    ) -> Option<bool> {
        if self.buyer.complete.is_none() {
            self.buy(index, w);
        }
        if self.buyer.complete.is_none() {
            self.buyer.current = Rental {
                start: w.read_bytes,
                last: w.read_bytes,
                ..Rental::default()
            };
            return None;
        }
        self.deliver(row, 0, w, emit)
    }

    fn deliver(
        &mut self,
        row: usize,
        skip: usize,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> Option<bool>,
    ) -> Option<bool> {
        let b = &mut self.buyer;
        let items = &b.complete.as_ref()?.row(row)[skip..];
        b.rows += 1;
        for &x in items {
            let Some(more) = emit(x as usize, w) else {
                return Some(false);
            };
            b.delivered += 1;
            if !more {
                return Some(false);
            }
        }
        Some(true)
    }
}
