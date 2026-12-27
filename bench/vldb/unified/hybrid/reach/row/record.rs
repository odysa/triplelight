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
                self.heads.next(nav, order, budget, stats)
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

    pub(in super::super) fn cover<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        (order, predicate): (Order, u64),
        budget: &mut Budget,
        stats: &mut Stats,
        prior: &Discovery,
        reached: &mut impl super::super::direct::Evidence,
    ) -> Result<(Option<Hit>, bool), Failure> {
        loop {
            let Some(hit) = self.record(nav, order, budget, stats, prior, |head| {
                reached.arrived(head)
            })?
            else {
                return Ok((None, false));
            };
            let Some(next) = hit.continuation else {
                return Ok((Some(hit), false));
            };
            let (changes, enqueue) = reached
                .frontier()
                .expect("selected coverage register")
                .include(nav, order, ([next, predicate], Some(hit.id)), budget, stats)?;
            // Even a covered owner can owe the first direct credit.
            if changes || hit.reached == Some(hit.id) {
                return Ok((Some(hit), enqueue));
            }
            stats.lookahead.excluded += 1;
        }
    }
}
