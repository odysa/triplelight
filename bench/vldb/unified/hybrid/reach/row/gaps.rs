//! Ordered certificates for a single suspended row. Neither shortcut
//! is valid just because two unrelated endpoint IDs happen to agree.
use super::{Budget, Hit, Navigator, Order, Pause, Pending, Row, Stats};

impl<P: Pause> Row<P> {
    /// Joint aliases share both roles. Their leader already provided
    /// the only possible delivery, and no other head has its live key.
    pub(super) fn joint_head<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        budget: &mut Budget,
        stats: &mut Stats,
    ) -> Option<Hit> {
        debug_assert!(J);
        let id = self.heads.next(nav, order, budget, stats)?;
        self.position.head(id);
        stats.direct_heads += 1;
        let continuation = match &mut budget.memo {
            Some(memo) => memo.resolve(nav, order[0], id, id, stats).0,
            None => nav.continuation(order[0], id, id, &mut stats.work),
        };
        Some(Hit {
            id,
            reached: Some(id),
            continuation,
        })
    }

    /// The current alias is dead. An active continuation must occur as
    /// a head or an exception on the opposite axis. Use their union as
    /// a conservative floor even when a different predicate is involved.
    pub(super) fn skip_dead<const J: bool>(
        &mut self,
        nav: &Navigator<J>,
        order: Order,
        id: u64,
        stats: &mut Stats,
    ) {
        let (Some(Pending::Alias(start, end, owner)), next) = self.position.resume() else {
            return;
        };
        if end - start < 8 {
            return;
        }
        // A remaining alias is strictly greater, so MAX cannot be here.
        let Some(lo) = id.checked_add(1) else { return };
        stats.gap_probes += 1;
        let w = &mut stats.work;
        let candidates = [
            &nav.db.core.domain[order[0]],
            nav.db.directory(order[0]).unwrap().aliases(),
        ];
        let floor = candidates
            .into_iter()
            .filter_map(|set| {
                let at = set.lower(lo, w);
                (at < set.len()).then(|| set.get(at, w))
            })
            .min();
        let from = match floor {
            None => end,
            Some(first) if first == lo => return,
            Some(first) => {
                let suffix = nav
                    .db
                    .directory(order[2])
                    .unwrap()
                    .span(owner, first, None, w);
                if suffix.is_empty() {
                    end
                } else {
                    suffix.start.clamp(start, end)
                }
            }
        };
        // Change one pending interval only. All other heap entries and
        // the cached head still participate in the same ordered merge.
        stats.skipped_aliases += (from - start) as u64;
        self.position.alias(id, owner, from, end, next);
    }
}
