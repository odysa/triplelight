//! A posting leader can occur only once in a row. Its positive
//! appearance on this cursor proves that an earlier row finished
//! its entire interval. No seed alone is a positive arrival.
use super::super::witness::Discovery;
use super::{Budget, Failure, Hit, Navigator, Order, Pause, Row, Stats};

impl<P: Pause> Row<P> {
    pub(in super::super) fn record<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
        prior: &Discovery,
        arrived: impl Fn(u64) -> bool,
    ) -> Result<Option<Hit>, Failure> {
        loop {
            // Joint intervals have just one deliverable key.
            let next = if J {
                self.heads.next(nav, order, stats)
            } else {
                self.resume(nav, order, budget, stats)?
            };
            let Some((id, head)) = self.smallest(next, budget) else {
                return Ok(None);
            };
            if id == head && arrived(head) {
                // Reset the delayed interval without reading its directory.
                // The head was consumed. Other pending intervals stay live.
                self.position.alias(id, head, 0, 0, None);
                stats.repeated_heads += 1;
                continue;
            }
            if J {
                stats.direct_heads += 1;
            }
            let continuation = match &mut budget.memo {
                Some(memo) => memo.resolve(nav, order[0], id, head, stats).0,
                None => nav.continuation(order[0], id, head, &mut stats.work),
            };
            if id != head {
                if let Some(k) = continuation {
                    // A larger prior arrival cannot rule out this witness.
                    if prior.dominated(k, id) {
                        stats.dominated += 1;
                        continue;
                    }
                } else {
                    if nav.db.core.terminals.is_none() {
                        self.skip_dead(nav, order, id, stats);
                    }
                    stats.suppressed += 1;
                    continue;
                }
            }
            return Ok(Some(Hit {
                id,
                reached: Some(head),
                continuation,
            }));
        }
    }
}
