//! A weighted demand keeps the producer's reservations alive until all
//! probes have retired. The directed plan binds keys, weights, physical
//! access and trace orientation together, including for inverse paths.
use super::{Axis, Crj, Order, Product, Strategy, count_axes, reservation};
use crate::{
    opt::representation::{Direction, Outcome, Rectangle, Sweep},
    opt::stats::Stats,
    path::EndpointFactor,
    storage::Snapshot,
};
use std::sync::OnceLock;

pub(in crate::path) fn sweep() -> Option<Sweep> {
    static SWEEP: OnceLock<Option<Sweep>> = OnceLock::new();
    *SWEEP.get_or_init(|| {
        Sweep::parse(&std::env::var("TL_CRJ_SWEEP").ok()?).filter(|s| *s != Sweep::Off)
    })
}

pub(in crate::path) struct Weighted<E> {
    input: [E; 2],
    rows: usize,
}

impl<E: EndpointFactor> Weighted<E> {
    /// Disjoint certificate cells and positive masses bound each
    /// intermediate sum by the size of the full witness bag.
    pub(in crate::path) fn new(input: [E; 2]) -> Option<Self> {
        let [left, right] = input.each_ref().map(|e| u64::try_from(e.axis().0).ok());
        let rows = usize::try_from(left?.checked_mul(right?)?).ok()?;
        Some(Self { input, rows })
    }

    pub(in crate::path) fn lengths(&self) -> [u64; 2] {
        self.input.each_ref().map(|e| e.axis().1.len() as u64)
    }

    pub(in crate::path) fn count(
        mut self,
        snapshot: &(impl Snapshot + ?Sized),
        mut batch: Crj<'_>,
        sweep: Sweep,
        plan: (Strategy, Option<usize>),
        stats: Option<&Stats>,
        budget: Option<u64>,
    ) -> Option<u64> {
        let (strategy, slots) = plan;
        let (predicate, orders) = batch.product_orders()?;
        let [n, m] = self.lengths();
        let [f, r] = orders.map(|order| snapshot.prefix_profile(order, &[predicate]));
        // Estimate the cheaper admissible shape. The exact oriented
        // reservation is enforced before allocating the first index.
        let bytes = reservation([n, m], strategy, slots, Order::Narrow)?;
        let mut demand = Rectangle::new(n, m, bytes).directions(f, r);
        // Profiles and degrees describe the same *oriented* predicate.
        // An alternate graph must never borrow the default graph's hints.
        static SYNOPSIS: OnceLock<bool> = OnceLock::new();
        if sweep == Sweep::Auto
            && let Some(stats) = stats
            && *SYNOPSIS.get_or_init(|| std::env::var("TL_CRJ_DEGREE").as_deref() == Ok("stats"))
        {
            let [left, right] = orders
                .map(|order| stats.predicate_degree(predicate, order == crate::model::Perm::Pos));
            demand = demand.degrees(left, right);
        }
        let decision = demand.choose(sweep, budget);
        match decision.operator() {
            Direction::Fallback => {
                decision.record_outcome(Outcome::Declined);
                return None;
            }
            Direction::RowFirst => (),
            Direction::ColumnFirst => {
                self.input.swap(0, 1);
                batch.transpose_product();
            }
        }
        let product = Product {
            lengths: self.lengths(),
            rows: self.rows,
            order: Order::Directed,
        };
        let result = count_axes(
            batch,
            product,
            strategy,
            slots,
            || Some(self.input),
            |factor, batch| {
                let (total, items) = factor.axis();
                Axis::collect(items, Some(total), || batch.check())
            },
        );
        decision.record_outcome(if result.is_some() {
            Outcome::Accepted
        } else {
            Outcome::Declined
        });
        result
    }
}
