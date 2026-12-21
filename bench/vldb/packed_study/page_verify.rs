//! Recheck three neighboring integer support points without affine hulls.
//! Read the bounded raw journal on stdin. Supply its row count and 28
//! nonnegative rates in report order. Validate the journal separately.
use std::{collections::VecDeque, io::Read};

const LIMIT: usize = 496 * 512;
const WIDTH: usize = LIMIT / 22 + 2;
const UNIT: i128 = 1 << 46;

fn payload(word: u64, arm: usize) -> usize {
    let selected = match arm {
        0 => false,
        1 => (word >> 45) & 16383 != 0,
        _ => word & (1u64 << (57 + arm)) != 0,
    };
    if selected {
        22
    } else {
        ((word >> 23) & 8191) as usize
    }
}

#[derive(Clone, Copy, Default)]
struct Event {
    at: u64,
    body: u16,
}

struct Account {
    tax: usize,
    staged: bool,
}

impl Account {
    fn width(&self, event: Event) -> usize {
        event.body as usize + if self.tax == 0 { 36 } else { 0 }
    }

    fn events(&self, input: &[u64], arm: usize) -> (Vec<Event>, i128) {
        let mut records = vec![Event::default(); input.len()];
        let mut mass = 0;
        for &word in input {
            let rank = word as usize % (1 << 23);
            let body = payload(word, arm) as u16;
            let r = &mut records[rank];
            assert!(r.body == 0 && (22..=6171).contains(&body));
            r.body = body;
            mass += (self.width(*r) + self.tax) as u64;
            r.at = mass;
        }
        (records, i128::from(mass))
    }

    // Walk back from each terminal. Greedy longest suffix is optimal
    // for hereditary single-interval capacity constraints.
    fn capacity(&self, events: &[Event], pages: bool) -> usize {
        let mut end = events.len();
        let mut runs = 0;
        while end > 0 {
            runs += 1;
            let mut first = end - 1;
            let mut count = usize::from(self.staged);
            let mut used = count * usize::from(events[first].body);
            while first > 0 && events[first - 1].at < events[first].at {
                count += 1;
                used += usize::from(events[first - 1].body);
                let bill = if pages {
                    512 * (used.div_ceil(512) + (36 * count).div_ceil(512))
                } else if self.tax == 0 {
                    used + 36 * count
                } else {
                    used + self.tax
                };
                if bill > LIMIT {
                    break;
                }
                first -= 1;
            }
            end = first;
        }
        runs
    }
}

// Prefix sums terminate immediately before the indexed event. 'time'
// is the mass of all events seen, including the indexed event.
// 'held' integrates preceding widths against each time difference.
#[derive(Clone, Copy)]
struct Prefix {
    time: i128,
    width: i128,
    total: i128,
    held: i128,
    fees: i128,
}

impl Prefix {
    fn append(previous: Option<Self>, event: Event, mode: &Account) -> Self {
        let time = i128::from(event.at);
        let mut prefix = Self {
            time,
            width: mode.width(event) as i128,
            total: 0,
            held: 0,
            fees: 0,
        };
        if let Some(p) = previous {
            prefix.total = p.total + p.width;
            prefix.held = p.held + prefix.total * (time - p.time);
            prefix.fees = p.fees + p.width * (p.width + 2 * mode.tax as i128);
        }
        prefix
    }
}

#[derive(Clone, Copy)]
struct Candidate {
    origin: Prefix,
    prior: i128,
    begins: usize,
    expires: usize,
}

struct Support<'a> {
    mode: &'a Account,
    rate: i128,
}

impl Support<'_> {
    fn subtotal(&self, start: Candidate, stop: Prefix) -> i128 {
        let s = start.origin;
        let tax = self.mode.tax as i128;
        let delta = stop.time - s.time;
        let held = stop.held - s.held - (s.total - tax) * delta;
        let bytes = stop.total - s.total + tax;
        let append = if self.mode.staged { stop.width } else { 0 };
        let release = bytes * bytes + 2 * append * (stop.width + tax + bytes);
        let bill = 2 * held + stop.fees - s.fees + tax * tax + release;
        start.prior + UNIT + self.rate * bill
    }

    // Future validity and the preference for a newer start are
    // monotone in the terminal rank. Locate the first winning endpoint
    // in the actual sequence, treating expiration as a forced switch.
    fn include(
        &self,
        live: &mut VecDeque<Candidate>,
        end: usize,
        ahead: &VecDeque<Prefix>,
        mut trial: Candidate,
    ) {
        while live.front().is_some_and(|a| a.expires < end)
            || live.get(1).is_some_and(|a| a.begins <= end)
        {
            live.pop_front();
        }
        while let Some(&old) = live.back() {
            let wins = |t: usize| {
                let stop = ahead[t - end];
                self.subtotal(trial, stop) <= self.subtotal(old, stop)
            };
            let mut low = end.max(old.begins);
            if wins(low) {
                live.pop_back();
                continue;
            }
            let mut high = old.expires + 1;
            while high > low + 1 {
                let mid = (low + high) / 2;
                if wins(mid) {
                    high = mid;
                } else {
                    low = mid;
                }
            }
            trial.begins = high;
            break;
        }
        if trial.begins <= trial.expires {
            live.push_back(trial);
        }
    }

    fn evaluate(&self, events: &[Event]) -> i128 {
        let mut live = VecDeque::<Candidate>::with_capacity(WIDTH);
        let mut ahead = VecDeque::<Prefix>::with_capacity(WIDTH);
        let mut result = 0;
        let mut first = 0;
        while first < events.len() {
            let mut end = first + 1;
            while end < events.len() && events[end - 1].at < events[end].at {
                end += 1;
            }
            let mut origin = Prefix::append(None, events[first], self.mode);
            let (mut prior, mut best) = (0, UNIT);
            for terminal in first + 1..end {
                while terminal + ahead.len() < end {
                    let previous = ahead.back().copied().unwrap_or(origin);
                    let event = events[terminal + ahead.len()];
                    let stop = Prefix::append(Some(previous), event, self.mode);
                    let debit = if self.mode.staged { stop.width } else { 0 };
                    if stop.total - origin.total + self.mode.tax as i128 + debit > LIMIT as i128 {
                        break;
                    }
                    ahead.push_back(stop);
                }
                assert!(!ahead.is_empty() && ahead.len() <= WIDTH);
                let trial = Candidate {
                    origin,
                    prior,
                    begins: terminal,
                    expires: terminal + ahead.len() - 1,
                };
                self.include(&mut live, terminal, &ahead, trial);
                assert!(live.len() <= WIDTH);
                prior = best;
                origin = ahead.pop_front().unwrap();
                best = (best + UNIT).min(self.subtotal(live[0], origin));
            }
            result += best;
            live.clear();
            ahead.clear();
            first = end;
        }
        result
    }
}

fn check(input: &[u64], arm: usize, test: usize, price: i128) -> String {
    let mode = Account {
        tax: 512 * (test / 2),
        staged: test % 2 == 1,
    };
    let (events, mass) = mode.events(input, arm);
    let cap = mode.capacity(&events, true);
    let virtual_cap = mode.capacity(&events, false);
    let point = |rate| {
        if rate == 0 {
            virtual_cap as i128 * UNIT
        } else {
            let support = Support { mode: &mode, rate };
            support.evaluate(&events) - 2 * rate * LIMIT as i128 * mass
        }
    };
    let left = point((price - 1).max(0));
    let value = point(price);
    let right = point(price + 1);
    assert!(left <= value && value >= right, "nonoptimal support");
    format!("{cap} {virtual_cap} {mass} {left} {value} {right}")
}

fn main() {
    let mut args = std::env::args().skip(1);
    let rows: usize = args.next().unwrap().parse().unwrap();
    let rates: Vec<i128> = args.map(|s| s.parse().unwrap()).collect();
    assert!(rows <= (1 << 23) * 256);
    assert!(rates.len() == 28 && rates.iter().all(|&r| (0..1 << 22).contains(&r)));
    let mut input = Vec::with_capacity(rows.div_ceil(256));
    let mut stdin = std::io::stdin().lock();
    for _ in 0..rows.div_ceil(256) {
        let mut bytes = [0; 8];
        stdin.read_exact(&mut bytes).unwrap();
        input.push(u64::from_le_bytes(bytes));
    }
    assert!(matches!(stdin.read(&mut [0]), Ok(0)));
    let mut checked = Vec::<String>::new();
    for arm in 0..7 {
        let alias = (0..arm).find(|&a| input.iter().all(|&v| payload(v, a) == payload(v, arm)));
        for test in 0..4 {
            let price = rates[4 * arm + test];
            let row = match alias {
                Some(a) if rates[4 * a + test] == price => checked[4 * a + test].clone(),
                _ => check(&input, arm, test, price),
            };
            println!("{arm} {test} {price} {row}");
            checked.push(row);
        }
    }
}
