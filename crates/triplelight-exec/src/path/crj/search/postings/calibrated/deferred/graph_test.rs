//! Standalone audit. The JavaScript graph runner supplies orientations,
//! keys and replies. The native clock independently recomputes every bid.

use super::saturated::{Clock, Head, Position};
use super::{Kernel, Role};
use std::collections::BTreeMap;

#[derive(Default)]
struct Bank {
    cells: Vec<Position>,
    ids: BTreeMap<(usize, u32, u32), u32>,
    parked: BTreeMap<(usize, u32), Head>,
    values: BTreeMap<u32, u32>,
    copies: BTreeMap<u32, usize>,
}

impl Bank {
    fn head(&mut self, clock: &mut Clock, side: usize, root: u32, key: (u32, u32)) -> Head {
        let id = *self.ids.entry((side, key.0, key.1)).or_insert_with(|| {
            let fresh = u32::try_from(self.cells.len()).unwrap();
            self.cells.push(Position::default());
            fresh
        });
        if let Some(old) = self.parked.remove(&(side, root)) {
            assert_eq!(old.id(), id);
            return old;
        }
        let n = self.copies.entry(id).or_default();
        *n += 1;
        assert!(*n <= 2);
        let role = [Role::Forward, Role::Reverse][side];
        clock.expose(&mut self.cells, id, role).unwrap()
    }

    fn replay(&mut self, clock: &mut Clock, single: bool, columns: &[&str], line: &str) -> u32 {
        let name = columns[0];
        let number = |i: usize| columns[i].parse::<u32>().unwrap();
        let mut firsts = 0;
        let mut left = self.head(clock, 0, number(2), (number(4), number(5)));
        let mut right = self.head(clock, 1, number(3), (number(6), number(7)));
        let increments: Vec<u32> = columns[9].split(',').map(|n| n.parse().unwrap()).collect();
        let before = clock.stats();
        let actual = if single {
            let mut aggregate = super::Event::default();
            for &dt in &increments {
                assert_eq!(aggregate.deliveries, 0);
                let step = clock.step(&mut self.cells, &mut left, &mut right).unwrap();
                assert_eq!(step.ticks, dt, "{line}");
                aggregate.ticks += step.ticks;
                aggregate.steps += step.steps;
                aggregate.reserves |= step.reserves;
                aggregate.activations |= step.activations;
                aggregate.deliveries = step.deliveries;
            }
            aggregate
        } else {
            clock
                .advance(&mut self.cells, &mut left, &mut right)
                .unwrap()
        };
        let expected = super::Event {
            ticks: number(8),
            steps: increments.len().try_into().unwrap(),
            reserves: number(10).try_into().unwrap(),
            activations: number(11).try_into().unwrap(),
            deliveries: number(12).try_into().unwrap(),
        };
        assert_eq!(actual, expected, "{line}");
        assert_eq!(actual.ticks, increments.iter().sum::<u32>());
        let after = clock.stats();
        let fresh = number(13);
        let saturated = number(14);
        let unread = fresh & saturated;
        assert_eq!(
            after.saturated_first - before.saturated_first,
            u64::from(unread.count_ones())
        );
        assert_eq!(
            after.saturated_deliveries - before.saturated_deliveries,
            u64::from(saturated.count_ones())
        );
        let new = if actual.ticks > 0 {
            saturated.count_ones()
        } else {
            0
        };
        assert_eq!(after.saturations - before.saturations, u64::from(new));
        for (side, head) in [left, right].into_iter().enumerate() {
            let bit = 1 << side;
            let value = columns[15 + side].parse::<i64>().unwrap();
            if !head.done() {
                assert_eq!(value, -1);
                assert_eq!(bit & (number(12) | fresh | saturated), 0);
                assert!(self.parked.insert((side, number(2 + side)), head).is_none());
                continue;
            }
            let value = u32::try_from(value).unwrap();
            assert_ne!(number(12) & bit, 0);
            let previous = self.values.insert(head.id(), value);
            assert_eq!(fresh & bit != 0, previous.is_none());
            if let Some(first) = previous {
                assert_eq!(value, first);
            }
            if unread & bit != 0 {
                firsts += 1;
                assert_ne!(actual.ticks, 0);
                assert_eq!(
                    value,
                    match name {
                        "small" => 10,
                        "bad-cache" => 0,
                        _ => 14,
                    }
                );
            }
        }
        assert_eq!(after.positions as usize, self.cells.len());
        firsts
    }
}

fn audit(single: bool) {
    let mut old = "";
    let mut total = 0;
    let mut cases = 0;
    let mut firsts = 0;
    let mut clock = Clock::new(2, 65536).unwrap();
    let mut bank = Bank::default();
    let mut round = 0;
    for line in include_str!("saturation.tsv").lines().skip(1) {
        let columns: Vec<_> = line.split_ascii_whitespace().collect();
        assert_eq!(columns.len(), 17);
        let name = columns[0];
        let number = |i: usize| columns[i].parse::<u32>().unwrap();
        if name != old {
            cases += 1;
            old = name;
            round = 0;
            clock = Clock::new(2, 65536).unwrap();
            bank = Bank::default();
        }
        total += 1;
        round += 1;
        assert_eq!(number(1), round);
        firsts += bank.replay(&mut clock, single, &columns, line);
    }
    assert_eq!((cases, total, firsts), (6, 179, 5));
}

#[test]
fn fifo_graph_bids_and_steps_match_the_exact_tape() {
    audit(false);
    audit(true);
}
