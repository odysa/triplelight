//! Stateful source-order navigation pays at most one rank interval per
//! moved column per touched predicate. A strict prefix can stop before
//! that investment. No admitted or declined transition repeats a row.
use super::{scale, OnceLock, Order, Relation, Triple, Work};

#[cfg(test)]
mod tests;

#[cfg(feature = "frontier_trace")]
thread_local! {
    static RECEIPT: std::cell::Cell<[u64; 8]> = const { std::cell::Cell::new([0; 8]) };
}

struct Plan {
    order: Order,
    bounds: (u64, Option<u64>),
    delay: bool,
    budget: usize,
}

fn enabled() -> Option<bool> {
    static POLICY: OnceLock<Option<bool>> = OnceLock::new();
    *POLICY.get_or_init(
        || match std::env::var("TL_SUCCINCT_CONTINUATION").as_deref() {
            Ok("frontier") => Some(true),
            Ok("eager") => Some(false),
            _ => None,
        },
    )
}

impl Relation {
    /// Available only to the standalone research driver. One receipt
    /// per visit on its calling thread, never attached to an index.
    #[cfg(feature = "frontier_trace")]
    pub fn take_frontier() -> [u64; 8] {
        RECEIPT.take()
    }

    pub(in super::super) fn try_continuation(
        &self,
        order: Order,
        prefix: &[u64],
        bounds: (u64, Option<u64>),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> bool {
        if order[2] != 2 || prefix.len() > 1 || !self.bands.is_detached() {
            return false;
        }
        let Some(delay) = enabled() else {
            return false;
        };
        let plan = Plan {
            order,
            bounds,
            delay,
            budget: scale::grant(),
        };
        let counts = self.frontier_scan(plan, prefix, w, emit);
        #[cfg(feature = "frontier_trace")]
        RECEIPT.set(counts.unwrap_or_default());
        counts.is_some()
    }

    fn frontier_scan(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<[u64; 8]> {
        let Plan {
            order,
            bounds: (lo, hi),
            delay,
            budget,
        } = plan;
        let [a, b, _] = order;
        // With S fixed each predicate contributes at most one PS row.
        if self.terminals.is_some()
            || !matches!((order, prefix), ([0, 1, 2], []) | ([1, 0, 2], [] | [_]))
        {
            return None;
        }
        if hi.is_some_and(|bound| lo >= bound) {
            return Some([0; 8]);
        }
        let fixed = match prefix {
            [p] => {
                let Some(id) = self.domain[1].lookup(*p, w) else {
                    return Some([0; 8]);
                };
                Some(id)
            }
            _ => None,
        };
        let d = &self.domain[order[prefix.len()]];
        let band =
            (if lo == 0 { 0 } else { d.lower(lo, w) })..hi.map_or(d.len(), |h| d.lower(h, w));
        if band.is_empty() {
            return Some([0; 8]);
        }
        let (first, second) = if let Some(p) = fixed {
            (p..p + 1, band)
        } else {
            (band, 0..self.domain[b].len())
        };
        let slots = if a == 0 { self.domain[1].len() } else { 1 };
        let stop = if a == 0 { first.end } else { second.end };
        let mut frontier = self
            .bands
            .frontier(slots, self.domain[2].len(), budget, w)?;
        let mut send = self.translator(None, emit);
        for id in first {
            let more = self.source_groups(order, id, second.clone(), w, &mut |s, p, r, w| {
                let slot = if a == 0 { p } else { 0 };
                frontier.row(
                    slot,
                    r,
                    |w| self.p_cut(p, stop, w),
                    delay,
                    w,
                    &mut |o, w| send([s as u32, p as u32, o as u32], w),
                )
            });
            if !more {
                break;
            }
            if a == 1 {
                frontier.reset();
            }
        }
        Some(frontier.counters())
    }
}
