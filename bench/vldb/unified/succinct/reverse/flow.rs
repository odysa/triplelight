//! Rent ordinary reverse endpoint probes. Optional projection can buy
//! all still-relevant subjects from the same two immutable matrices.
//! Neither an external callback nor its term lookups pays for a switch.
use super::super::bits::SubjectFlow;
use super::{Relation, Reverse, Span, SubjectSink, Work};
use std::sync::OnceLock;

// At most 32 source planes at 2 sparse ranks and 1 initial word,
// then 32 object levels at <= 6 dense ranks and 2 initial words.
// The ternary case repeats two exception ranks. Sparse ranks read
// <= 9 words and dense ranks <= 3. Four packed selects read <= 36
// each and the two delimiter cursors seed <= 1 word each.
const OPEN: u64 = 16 << 10;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Method {
    Off,
    Carry,
    Pull,
    Paid,
    Quarter,
    Tree,
    TreeQuarter,
}

impl Method {
    fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "off" => Self::Off,
            "carry" => Self::Carry,
            "pull" => Self::Pull,
            "paid" => Self::Paid,
            "quarter" => Self::Quarter,
            "tree" => Self::Tree,
            "tree-quarter" => Self::TreeQuarter,
            _ => return None,
        })
    }

    pub(super) fn configured() -> Self {
        static MODE: OnceLock<Method> = OnceLock::new();
        *MODE.get_or_init(|| {
            std::env::var("TL_SUCCINCT_REVERSE_PIPE")
                .ok()
                .as_deref()
                .and_then(Self::parse)
                .unwrap_or(Self::Off)
        })
    }

    fn factor(self) -> u64 {
        match self {
            Self::Paid | Self::Tree => 1,
            Self::Quarter | Self::TreeQuarter => 4,
            _ => 0,
        }
    }
}

#[derive(Default)]
pub(super) struct Bill {
    eligible: bool,
    support: usize,
    rented: usize,
    spent: u64,
    open: u64,
    offered: u64,
    bought: bool,
    charged: u64,
    skipped: usize,
    delivered: usize,
}

impl Relation {
    pub(super) fn reverse_policy(
        &self,
        mut q: Reverse,
        band: Span,
        method: Method,
        w: &mut Work,
        emit: &mut SubjectSink,
        bill: &mut Bill,
    ) -> bool {
        if q.len() == 0 {
            return true;
        }
        if band.start > 0 {
            q.span.start = q.boundary(self, band.start, w);
        }
        if band.end < self.domain[0].len() {
            q.span.end = q.boundary(self, band.end, w);
        }
        bill.support = q.len();
        if method == Method::Off
            || q.len() == 0
            || self.forest.is_some()
            || self.terminals.is_some()
            || (self.bands.flat().is_none() && !self.bands.is_forked() && !self.bands.is_clipped())
            || self.bands.edges() > u32::MAX as usize
            || (method.factor() > 0 && q.len() == band.len())
            || (matches!(method, Method::Paid | Method::Quarter)
                && q.len() >= 16
                && q.len() >= band.len().div_ceil(4))
        {
            return self.reverse_run(&q, band, w, emit);
        }
        bill.eligible = true;
        if method == Method::Carry {
            // Existing monotone cursor control. Each new ordinal can
            // still perform a random select at every depth.
            // A projected O leg keeps its ordinary owner search.
            let mut object = self.bands.flat().map(|m| m.back_cursor(0, true, w));
            let mut row = self.bands.starts().owner_cursor(w);
            let mut predicate = self.predicates.back_cursor(0, true, w);
            let mut subject = self.subjects.owner_cursor(w);
            for y in q.span {
                let before = w.read_bytes;
                let ps = if let Some(lookup) = &mut object {
                    let (o, edge) = lookup(y, w);
                    debug_assert_eq!(o, q.o);
                    row(edge, w)
                } else {
                    self.bands.owner(y, w)
                };
                let (p, group) = predicate(ps, w);
                let s = subject(group, w);
                debug_assert_eq!(p, q.p);
                bill.spent += w.read_bytes - before;
                bill.rented += 1;
                if !emit(s, w) {
                    return false;
                }
            }
            return true;
        }
        self.pull_subjects(q, band, method.factor(), w, emit, bill)
    }

    /// Probe at most once. If the quote still exceeds the available
    /// credit, ordinary subject navigation continues while the stream is dormant.
    #[inline(never)]
    fn pull_subjects(
        &self,
        q: Reverse,
        band: Span,
        beta: u64,
        w: &mut Work,
        emit: &mut SubjectSink,
        bill: &mut Bill,
    ) -> bool {
        let end = band.end;
        let offer = |first: usize, w: &mut Work, bill: &mut Bill| {
            let at = w.read_bytes;
            let (flow, terminal, pending) = SubjectFlow::seed(self, first..end, q.p, q.o, w)
                .expect("admitted nonempty subject projection");
            assert_eq!(terminal, q.span.start + bill.rented..q.span.end);
            bill.open = w.read_bytes - at;
            assert!(bill.open <= OPEN);
            bill.offered = bill.open + pending;
            flow
        };
        let mut resume = band.start;
        let mut seed = if beta == 0 {
            offer(resume, w, bill)
        } else {
            // A bisection can certify many hits, or find an empty child.
            // Charge only the ranks and selections up to this hit. Pause
            // the ordinary walk on acceptance, after the external sink
            // has agreed to take more. A stop cannot pay for a switch.
            let mut last = w.read_bytes;
            let mut pending = None;
            let mut purchased = false;
            let done = self.reverse_run(&q, band, w, &mut |s, w| {
                bill.spent += w.read_bytes - last;
                bill.rented += 1;
                debug_assert!(s >= resume && s < end);
                if !emit(s, w) {
                    return false;
                }
                resume = s + 1;
                if bill.rented < bill.support && bill.spent >= beta * OPEN {
                    pending.get_or_insert_with(|| offer(resume, w, bill));
                    if bill.spent >= beta * bill.offered {
                        purchased = true;
                        return false;
                    }
                }
                last = w.read_bytes;
                true
            });
            if !purchased {
                return done;
            }
            debug_assert!(!done);
            pending.unwrap()
        };
        let price = bill.offered;
        bill.bought = true;
        loop {
            let at = w.read_bytes;
            let block = seed.next(w);
            bill.charged += w.read_bytes - at;
            assert!(bill.open + bill.charged <= price);
            let Some((first, mut flags)) = block else {
                debug_assert_eq!(bill.open + bill.charged, price);
                debug_assert_eq!(bill.delivered + bill.rented, bill.support);
                return true;
            };
            while flags != 0 {
                let s = first + flags.trailing_zeros() as usize;
                flags &= flags - 1;
                if s < resume {
                    // Ordered scalar probes may have served a prefix
                    // after seeding. Replaying it is fully charged.
                    bill.skipped += 1;
                    continue;
                }
                bill.delivered += 1;
                if !emit(s, w) {
                    return false;
                }
            }
        }
    }
}

#[cfg(any(test, feature = "reverse_trace"))]
impl Relation {
    /// Same term translation and cut semantics as a reverse fixed-key
    /// visit. The only override is a per-call reporting method.
    pub fn reverse_probe(
        &self,
        pair: [u64; 2],
        bounds: (u64, Option<u64>),
        policy: &str,
        w: &mut Work,
        emit: &mut dyn FnMut([u64; 3]) -> bool,
    ) -> Option<[u64; 11]> {
        use super::super::scan::Tail;
        let mode = Method::parse(policy)?;
        if self.terminals.is_some() {
            return None;
        }
        let mut bill = Bill::default();
        let (lo, hi) = bounds;
        if let Some(mut row) = self.fixed([2, 1, 0], &pair, w) {
            let subjects = &self.domain[0];
            let band = subjects.lower(lo, w)..hi.map_or(subjects.len(), |v| subjects.lower(v, w));
            if !band.is_empty() {
                let Tail::Subjects(query) = self.tail(0, row, w)? else {
                    return None;
                };
                self.reverse_policy(
                    query,
                    band,
                    mode,
                    w,
                    &mut |s, w| {
                        row[0] = s;
                        w.decoded += 1;
                        emit(std::array::from_fn(|i| self.domain[i].get(row[i], w)))
                    },
                    &mut bill,
                );
            }
        }
        Some([
            u64::from(bill.eligible),
            bill.support as u64,
            bill.rented as u64,
            bill.spent,
            bill.open,
            bill.offered,
            u64::from(bill.bought),
            bill.charged,
            bill.skipped as u64,
            bill.delivered as u64,
            std::mem::size_of::<SubjectFlow<'_>>() as u64,
        ])
    }
}

#[cfg(test)]
mod tests;
