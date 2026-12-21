//! Uniform prices for compulsory retention. Each positive-price
//! envelope has a bounded useful age, even on a single enormous chain.
pub(super) mod departure;
pub(super) mod rounded;

use super::{ENTRY, Journal, PAGE};
use std::collections::VecDeque;

const SCALE: i128 = 1 << 32;
const HALF: usize = 9_000;
const WINDOW: usize = 2 * HALF;
const _: () = assert!((22 + ENTRY) as i128 * (HALF * HALF) as i128 > SCALE);

#[derive(Clone, Copy)]
struct Line {
    weight: i128,
    intercept: i128,
    start: usize,
    runs: usize,
}

impl Line {
    fn at(self, x: i128) -> i128 {
        self.intercept - x * self.weight
    }

    fn redundant(self, a: Self, c: Self) -> bool {
        (self.intercept - a.intercept) * (c.weight - self.weight)
            >= (c.intercept - self.intercept) * (self.weight - a.weight)
    }
}

#[derive(Default)]
struct Evaluation {
    value: i128,
    runs: usize,
    peak: usize,
}

fn priced(journal: &Journal, lengths: &[u16], price: i128) -> Evaluation {
    assert!(price >= 1 && price <= 2 * SCALE / PAGE as i128);
    let mut result = Evaluation::default();
    let mut lines = VecDeque::with_capacity(WINDOW.min(lengths.len() + 1));
    let mut weight = 0;
    let mut charged = 0;
    for (i, frame) in journal.ranks.iter().enumerate() {
        if lines.is_empty() {
            weight = 0;
            charged = 0;
            lines.push_back(Line {
                weight,
                intercept: 0,
                start: i,
                runs: 0,
            });
        }
        // Splitting after the first HALF elements saves over one full
        // request charge by the time WINDOW consecutive elements arrive.
        while lines[0].start + WINDOW <= i + 1 {
            lines.pop_front();
        }
        let x = i128::from(frame.arrival) * price;
        while lines.len() >= 2 && lines[0].at(x) >= lines[1].at(x) {
            lines.pop_front();
        }
        let bytes = i128::from(lengths[i]) + ENTRY as i128;
        weight += bytes;
        charged += bytes * x;
        let runs = lines[0].runs + 1;
        let intercept = SCALE + weight * x + lines[0].at(x);
        if journal
            .ranks
            .get(i + 1)
            .is_none_or(|f| f.arrival < frame.arrival)
        {
            result.value += intercept - charged;
            result.runs += runs;
            lines.clear();
        } else {
            let next = Line {
                weight,
                intercept,
                start: i + 1,
                runs,
            };
            while lines.len() >= 2 && lines[lines.len() - 1].redundant(lines[lines.len() - 2], next)
            {
                lines.pop_back();
            }
            lines.push_back(next);
        }
        result.peak = result.peak.max(lines.len());
        assert!(lines.len() <= WINDOW);
    }
    result.value -= price * PAGE as i128 * lengths.len().saturating_sub(1) as i128;
    result
}

#[derive(Default)]
pub(super) struct Bound {
    chains: usize,
    capacity: usize,
    price: i128,
    value: i128,
    rounds: usize,
    peak: usize,
}

impl Bound {
    pub(super) fn lower(&self) -> usize {
        self.capacity
            .max(((self.value + SCALE - 1) / SCALE) as usize)
    }

    pub(super) fn print(&self, name: &str) {
        let Self {
            chains,
            capacity,
            price,
            value,
            rounds,
            peak,
        } = self;
        println!(
            "output_bound scenario={name} chains={chains} capacity={capacity} price={price} value={value} scale={SCALE} lower={} rounds={rounds} peak={peak}",
            self.lower()
        );
    }
}

pub(super) fn bound(journal: &Journal, lengths: &[u16]) -> Bound {
    assert_eq!(journal.ranks.len(), lengths.len());
    let mut out = Bound::default();
    let mut used = 0;
    for (i, &n) in lengths.iter().enumerate() {
        let width = ENTRY + usize::from(n);
        assert!((58..=6207).contains(&width));
        let start = i == 0 || journal.ranks[i].arrival < journal.ranks[i - 1].arrival;
        out.chains += usize::from(start);
        if start || used + width > PAGE {
            out.capacity += 1;
            used = 0;
        }
        used += width;
    }
    out.value = out.chains as i128 * SCALE;
    if lengths.len() < 2 {
        return out;
    }
    let (mut low, mut high) = (1, 2 * SCALE / PAGE as i128);
    while low <= high {
        let p = (low + high) / 2;
        let step = priced(journal, lengths, p);
        out.peak = out.peak.max(step.peak);
        out.rounds += 1;
        if step.value > out.value {
            out.price = p;
            out.value = step.value;
        }
        // Its sign is that of the slope of this minimizing partition
        // after subtracting the common price of the memory budget.
        match step.value.cmp(&(step.runs as i128 * SCALE)) {
            std::cmp::Ordering::Greater => low = p + 1,
            std::cmp::Ordering::Less => high = p - 1,
            std::cmp::Ordering::Equal => break,
        }
    }
    assert!(out.rounds <= 16);
    out
}
