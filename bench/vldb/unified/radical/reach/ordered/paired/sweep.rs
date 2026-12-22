//! Complete one active endpoint at a time against a bank of passive
//! opposite signatures. Reverse reorders independent clocks, so its
//! scalar packed-read sum survives but its cache trace can change.
use super::{
    bank, Budget, Cursor, Demand, Failure, Graph, Product, Request, Retirement, Schedule, Search,
    Work,
};

impl Request<'_> {
    pub(super) fn sweep(
        &self,
        graph: &Graph<'_>,
        left: &Demand,
        right: &Demand,
        budget: &mut Budget,
        w: &mut Work,
        product: &mut Product,
    ) -> Result<(), Failure> {
        let backward = matches!(self.schedule, Schedule::Fixed([false, true]));
        let (rows, cols) = if backward {
            (right, left)
        } else {
            (left, right)
        };
        let active = usize::from(backward);
        let passive = 1 - active;
        let mut bill = Retirement {
            backward,
            ..Retirement::default()
        };
        let mut peers = bank(self.trace, cols, !backward, budget)?;
        let mut cursor = Cursor::seed(&[], backward, self.trace, budget)?;
        let mut output = Vec::new();
        let mut opposite = Vec::new();
        product.stats.seeded[passive] = peers.iter().map(Cursor::visits).sum();
        product.stats.reached[passive] = product.stats.seeded[passive];
        for i in 0..rows.len() {
            cursor.restart(rows.heads(i), budget, &mut bill)?;
            product.stats.seeded[active] += cursor.visits();
            let start = product.hits.len();
            for (j, peer) in peers.iter_mut().enumerate() {
                let mut search = Search::new(graph, self.schedule, &mut product.stats, budget, w);
                let (a, b, meeting) = if backward {
                    (j, i, search.meet(peer, &mut cursor)?)
                } else {
                    (i, j, search.meet(&mut cursor, peer)?)
                };
                if let Some(meeting) = meeting {
                    product.hit([(left, a), (right, b)], meeting, self.trace, budget)?;
                }
            }
            product.stats.reached[active] += cursor.visits();
            let count = cursor.visits() as usize;
            bill.longest = bill.longest.max(count);
            cursor.account(active, &mut product.stats);
            if self.trace {
                let wins = product.hits[start..].iter_mut().map(|h| &mut h.meeting);
                let tree = cursor.retire(wins, budget, &mut bill)?;
                budget.push(&mut output, tree)?;
            }
        }
        if self.trace {
            for peer in peers {
                budget.push(&mut opposite, peer.trace())?;
            }
            if backward {
                w.sorted += product.hits.len() as u64;
                product.hits.sort_unstable_by_key(|h| (h.a, h.b));
                std::mem::swap(&mut output, &mut opposite);
            }
            product.forward = output;
            product.reverse = opposite;
        }
        product.stats.retired = Some(bill);
        Ok(())
    }
}
