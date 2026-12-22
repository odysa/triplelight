//! The portable adapters check one bounded SPO sample against a sorted
//! reference, independent of the compressed strip reader's own meter.
use crate::{
    adaptive::{BuildBill, Policy, Relation, SortPlan, Strategy, Sweep, SweepBill, SweepPlan},
    contract::{Index, Triple, Work, ORDERS},
};

pub(super) fn verify(rows: &[Triple]) -> bool {
    let policy = Policy {
        strategy: Strategy::Anchors,
        ..Default::default()
    };
    let index = Relation::with_policy(rows, policy, |_, _, _| 1);
    let mut expected = rows.to_vec();
    expected.dedup();
    let mut primary = Vec::new();
    index.write(&mut primary).unwrap();
    for plan in SortPlan::ALL {
        let Ok((
            other,
            BuildBill {
                slot_rows,
                predicates,
                ..
            },
        )) = Relation::assemble(rows, policy, plan)
        else {
            return false;
        };
        let mut bytes = Vec::new();
        other.write(&mut bytes).unwrap();
        if primary != bytes
            || slot_rows.iter().sum::<usize>() != expected.len()
            || predicates > expected.len()
        {
            return false;
        }
    }
    for order in ORDERS {
        expected.sort_unstable_by_key(|r| order.map(|i| r[i]));
        for plan in SweepPlan::ALL
            .into_iter()
            .chain(SweepPlan::RUNS)
            .chain(SweepPlan::DENSE)
            .chain(SweepPlan::WINDOWS)
            .chain(SweepPlan::CHAINS)
        {
            let mut got = Vec::new();
            let query = Sweep {
                order,
                prefix: &[],
                lo: 0,
                hi: None,
                plan,
            };
            let mut cost = SweepBill::new(4096);
            index.sweep(query, &mut Work::default(), &mut cost, &mut |row| {
                got.push(row);
                true
            });
            if got != expected || cost.fallback || cost.space.peak > 4096 {
                return false;
            }
        }
    }
    true
}
