//! Query-local ski rental at retained row boundaries. Only immutable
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
}

impl Purchase {
    pub(in super::super::super) fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "off" => Self::Off,
            "eager" => Self::Eager,
            "match" => Self::Match,
            "quarter" => Self::Quarter,
            _ => return None,
        })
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

    pub(in super::super) fn rent(&mut self, reads: u64) {
        let b = &mut self.buyer;
        b.spent += reads;
        b.largest = b.largest.max(reads);
        b.billed += 1;
    }

    fn buy(&mut self, index: &Bands, w: &mut Work) {
        let b = &self.buyer;
        let q = b.quote;
        let copies = match b.policy {
            Purchase::Off => return,
            Purchase::Eager => 0,
            Purchase::Match => 1,
            Purchase::Quarter => 4,
        };
        if b.spent < q.reads * copies || b.denied {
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
        let b = &mut self.buyer;
        let items = b.complete.as_ref()?.row(row);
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
