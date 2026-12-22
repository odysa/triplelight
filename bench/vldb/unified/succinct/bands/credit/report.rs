//! Query-local ski rental at retained rows or callbacks. Only immutable
//! object work contributes to the buy threshold. The caller keeps its
//! source position and any detached-column merge heads across the switch.
use super::super::forks::Remainder;
use super::{Bands, Packet, Space, Work};

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(in super::super::super) enum Purchase {
    #[default]
    Off,
    Eager,
    Match,
    Quarter,
    Callback,
    Cautious,
    Remaining,
    Reserved,
    Fit,
    FitQuarter,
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
            "remaining" => Self::Remaining,
            "remaining-quarter" => Self::Reserved,
            "fit" => Self::Fit,
            "fit-quarter" => Self::FitQuarter,
            _ => return None,
        })
    }

    fn constrained(self) -> bool {
        matches!(self, Self::Fit | Self::FitQuarter)
    }

    fn scoped(self) -> bool {
        self.constrained() || matches!(self, Self::Remaining | Self::Reserved)
    }

    fn partial(self) -> bool {
        self.scoped() || matches!(self, Self::Callback | Self::Cautious)
    }

    fn threshold(self, quote: u64) -> u64 {
        match self {
            Self::Off => u64::MAX,
            Self::Eager => 0,
            Self::Match | Self::Callback | Self::Remaining | Self::Fit => quote,
            Self::Quarter | Self::Cautious | Self::Reserved | Self::FitQuarter => 4 * quote,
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

pub(in super::super) enum Report {
    Whole { values: Vec<u32>, cuts: Vec<u32> },
    Interval { next: usize, packet: Packet },
}

impl Report {
    pub(in super::super) fn new(values: Vec<u32>, cuts: Vec<u32>) -> Self {
        Self::Whole { values, cuts }
    }
    pub(in super::super) fn range(next: usize, packet: Packet) -> Self {
        Self::Interval { next, packet }
    }
    fn row(&mut self, r: usize, w: &mut Work) -> &[u32] {
        match self {
            Self::Whole { values, cuts } => {
                if cuts.is_empty() {
                    &values[r..=r]
                } else {
                    &values[cuts[r] as usize..cuts[r + 1] as usize]
                }
            }
            Self::Interval { next, packet } => {
                assert_eq!(*next, r);
                *next += 1;
                packet.report_group(w)
            }
        }
    }

    fn bytes(&self) -> usize {
        match self {
            Self::Whole { values, cuts } => 4 * (values.capacity() + cuts.capacity()),
            Self::Interval { packet, .. } => packet.bytes(),
        }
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
    length: usize,
    final_group: bool,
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
    end: Option<usize>,
    range: [u64; 9],
}

struct Reservation {
    peak: usize,
    part: Option<Remainder>,
}

impl Buyer {
    /// The fit policy permits only an independently certified interval
    /// if the whole inverse is unaffordable. Both decisions are made
    /// from immutable dimensions before interrupting an active reader.
    fn reserve(&self, index: &Bands, row: usize, room: usize) -> Option<Reservation> {
        let q = self.quote;
        if q.peak > room && !self.policy.constrained() {
            return None;
        }
        let part = self.end.and_then(|end| index.remainder(row..end, q));
        let peak = part.as_ref().map_or(q.peak, Remainder::peak);
        (peak <= room).then_some(Reservation { peak, part })
    }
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

    pub(super) fn ordered_end(&mut self, end: usize) {
        if self.buyer.policy.scoped() {
            self.buyer.end = Some(end);
        }
    }

    pub(super) fn group_length(&mut self, length: usize) {
        if self.buyer.current.final_group {
            self.buyer.current.length = length;
        }
    }

    pub(super) fn range(&self) -> [u64; 9] {
        self.buyer.range
    }

    pub(in super::super) fn events(&self) -> [u64; 4] {
        self.buyer.events
    }

    /// An external stop always wins. When interruption is internal,
    /// the returned false asks the retained reader to unwind only.
    /// No scratch can grow on that path. It can only be returned.
    pub(in super::super) fn after(
        &mut self,
        index: &Bands,
        row: usize,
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
        if r.final_group && r.accepted == r.length {
            b.range[0] = 2;
            b.range[1] = b.end.unwrap() as u64 - 1;
            b.range[2] = b.end.unwrap() as u64;
            return result;
        }
        if b.quote.peak > room && b.reserve(index, row, room).is_none() {
            // Denial is sticky. A later retry could change which
            // callback funded the purchase and its overshoot bound.
            b.denied = true;
            return result;
        }
        b.current.paused = true;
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
        self.buy(index, row, w);
        self.deliver(row, skip, w, emit)
            .expect("reserved callback completion")
    }

    fn buy(&mut self, index: &Bands, row: usize, w: &mut Work) {
        let b = &self.buyer;
        let q = b.quote;
        if b.policy == Purchase::Off || b.spent < b.policy.threshold(q.reads) || b.denied {
            return;
        }
        // Unwinding can release scratch. The reservation cannot grow
        // because its interval depends only on immutable dimensions.
        let Some(Reservation { peak, part }) = b.reserve(index, row, self.window_bytes()) else {
            self.buyer.denied = true;
            return;
        };
        assert!(peak <= q.peak && self.permit(peak));
        let start = w.read_bytes;
        let result = if let Some(part) = part {
            let (report, status) = part.load(index, w);
            self.buyer.range = status;
            report
        } else {
            index.buy_report(w)
        };
        let reads = w.read_bytes - start;
        assert!(reads <= q.reads);
        assert!(result.bytes() <= q.held && result.bytes() <= peak);
        if self.buyer.range[0] == 0 {
            assert_eq!(q.held, result.bytes());
        }
        self.give_back(peak - result.bytes());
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
            self.buy(index, row, w);
        }
        if self.buyer.complete.is_none() {
            self.buyer.current = Rental {
                start: w.read_bytes,
                last: w.read_bytes,
                final_group: self.buyer.end == Some(row + 1),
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
        let items = &b.complete.as_mut()?.row(row, w)[skip..];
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
