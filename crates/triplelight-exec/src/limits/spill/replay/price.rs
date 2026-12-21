//! Small price curve computed before a tentative scan. At most
//! two terminal intervals can cover a candidate prefix. The first
//! applicable one is always cheaper than the second.
use crate::MemoryBudget;
use std::cell::Cell;

#[derive(Clone, Copy)]
pub(crate) struct Prices {
    original: usize,
    h: u64,
    pivot: Option<usize>,
    bands: [Option<(usize, usize)>; 2],
}

impl Prices {
    pub(crate) fn new(
        original: usize,
        headers: u128,
        pivot: Option<u128>,
        bands: [Option<(u128, u128)>; 2],
    ) -> Self {
        // Endpoints already fit the opening and original slot limits.
        Self {
            original,
            h: headers as u64,
            pivot: pivot.map(|p| p as usize),
            bands: bands.map(|band| band.map(|(lo, through)| (lo as usize, through as usize))),
        }
    }

    pub(crate) fn maximum(&self) -> usize {
        self.bands
            .iter()
            .flatten()
            .map(|(_, end)| *end)
            .max()
            .expect("reference path fits")
    }

    pub(crate) fn bill(&self, covered: usize) -> i128 {
        let r = self.original + covered;
        let (lo, _) = self
            .bands
            .iter()
            .flatten()
            .find(|(_, end)| *end >= r)
            .expect("candidate within maximum");
        let pivot = self.pivot.map_or(0, |p| p.max(r));
        (pivot as i128 + r.max(*lo) as i128) * i128::from(self.h)
    }
}

/// These prices do not change entry to the trial. They affect only
/// the restart chosen after an actual overflow.
pub(crate) struct Trial {
    weight: u8,
    baseline: u128,
    keep: usize,
    offers: Option<(Prices, u8, bool)>,
}

impl Trial {
    pub(crate) fn fixed(weight: u8, baseline: u128, keep: usize) -> Self {
        Self {
            weight,
            baseline,
            keep,
            offers: None,
        }
    }

    pub(crate) fn observe(mut self, prices: Prices, value: u8, grouped: bool) -> Self {
        if value > 0 && prices.maximum() - prices.original > self.keep {
            self.offers = Some((prices, value, grouped));
        }
        self
    }

    pub(super) fn admitted(&self, build: u64, probe: u64) -> bool {
        (build as u128 + probe as u128) * self.weight as u128 <= self.baseline
    }

    pub(super) fn start(self, probe: u64) -> (usize, Option<Observer>) {
        let offers = self.offers.map(|(prices, value, grouped)| Observer {
            end: prices.maximum() - prices.original,
            prices,
            initial: self.keep,
            ceiling: i128::from(probe) * i128::from(value),
            value,
            grouped,
            state: Cell::new(State::default()),
        });
        (self.keep, offers)
    }
}

#[derive(Clone, Copy, Default)]
struct State {
    best: Option<i128>,
    positions: usize,
    evaluations: usize,
    wins: usize,
    stopped: bool,
}

pub(super) struct Observer {
    prices: Prices,
    initial: usize,
    end: usize,
    ceiling: i128,
    value: u8,
    grouped: bool,
    state: Cell<State>,
}

impl Observer {
    /// The first return value is the new protected count, if this
    /// candidate wins. The second seals the choice for this scan.
    pub(super) fn consider(&self, offset: u64, rank: u64) -> (Option<usize>, bool) {
        let mut state = self.state.get();
        let rows = self.initial + state.positions;
        let mut winner = None;
        let last = rows == self.end;
        // All later compatible partners in this probe have precisely
        // the same byte offset and can only cost more. The first
        // eligible candidate may itself be partway through a probe.
        if !self.grouped || state.positions == 0 || rank == 0 {
            let bill = self.prices.bill(rows);
            let reward = i128::from(offset) * i128::from(self.value) - bill;
            state.evaluations += 1;
            if state.best.is_none_or(|best| reward > best) {
                state.best = Some(reward);
                state.wins += 1;
                winner = Some(rows);
            }
            // No future offset exceeds the entire probe length.
            // Prices are nondecreasing. Ties keep the earlier prefix.
            state.stopped =
                self.grouped && !last && state.best.is_some_and(|best| self.ceiling - bill <= best);
        }
        state.positions += 1;
        self.state.set(state);
        (winner, last || state.stopped)
    }

    pub(super) fn report(&self, budget: &MemoryBudget) {
        let state = self.state.get();
        budget.observed_prices(
            state.positions,
            state.evaluations,
            state.wins,
            state.stopped,
        );
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn observed_trial_gates_are_exact_at_the_file_size_limit() {
        let large = u64::MAX;
        let price = 2 * large as u128 * 255;
        assert!(Trial::fixed(255, price, 0).admitted(large, large));
        assert!(!Trial::fixed(255, price - 1, 0).admitted(large, large));
        assert!(Trial::fixed(0, 0, 0).admitted(large, large));
        let prices = Prices::new(258, 48, None, [Some((258, 261)), None]);
        let trial = Trial::fixed(1, 0, 0).observe(prices, 0, true);
        assert!(trial.start(100).1.is_none());
        let trial = Trial::fixed(1, 0, 3).observe(prices, 255, true);
        assert!(trial.start(100).1.is_none());
    }

    fn compare(offsets: &[u64]) {
        for pivot in [None, Some(262)] {
            for left in [None, Some((258, 261))] {
                let prices = Prices::new(258, 48, pivot, [left, Some((545, 264))]);
                for first in [0, 3] {
                    for value in [1u8, 8, 32, 128, 255] {
                        // Brute-force the objective with no cutoff or
                        // grouping. Use the last term to break ties.
                        let expected = (first..offsets.len())
                            .max_by_key(|&j| {
                                let score =
                                    i128::from(offsets[j]) * i128::from(value) - prices.bill(j);
                                (score, std::cmp::Reverse(j))
                            })
                            .unwrap();
                        for grouped in [false, true] {
                            let scan = Trial::fixed(0, 0, first)
                                .observe(prices, value, grouped)
                                .start(offsets.last().unwrap() + 1)
                                .1
                                .unwrap();
                            let mut choice = None;
                            let mut rank = 0;
                            for j in first..offsets.len() {
                                rank = if j != 0 && offsets[j] == offsets[j - 1] {
                                    rank + 1
                                } else {
                                    0
                                };
                                let (winner, done) = scan.consider(offsets[j], rank);
                                choice = winner.or(choice);
                                if done {
                                    assert_eq!(choice, Some(expected));
                                    break;
                                }
                                assert!(j + 1 < offsets.len());
                            }
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn observed_restart_ties_partial_records_plateaus_and_jumps() {
        fn visit(offsets: &mut [u64; 7], at: usize, legal: &[u64]) -> usize {
            if at == offsets.len() {
                compare(offsets);
                return 1;
            }
            let mut count = 0;
            for (i, &offset) in legal.iter().enumerate() {
                offsets[at] = offset;
                count += visit(offsets, at + 1, &legal[i..]);
            }
            count
        }
        let count = visit(&mut [0; 7], 0, &[0, 1, 24, 48, 49, 96, u64::MAX - 1]);
        assert_eq!(count, 1716);
    }
}
