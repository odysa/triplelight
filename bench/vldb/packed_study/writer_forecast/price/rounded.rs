//! Affine lower envelopes for irregular journals with page-rounded prefixes.
//! All arithmetic is integral, including line visibility at another line's expiry.
use super::{ENTRY, Evaluation, Journal, Line, VecDeque};

const SCALE: i128 = 1 << 46;
const PAGE: usize = 512;
const PAGES: usize = 496;
const SPACE: i128 = (PAGE * PAGES) as i128;
const LIMIT: usize = SPACE as usize / 22 + 2;

struct Data<'a> {
    journal: &'a Journal,
    bodies: &'a [u16],
    tax: i128,
    mass: Vec<u64>,
}

impl<'a> Data<'a> {
    fn new(journal: &'a Journal, bodies: &'a [u16], tax: i128) -> Self {
        let mut data = Self {
            journal,
            bodies,
            tax,
            mass: Vec::with_capacity(bodies.len()),
        };
        let mut mass = 0;
        for &rank in &journal.order {
            mass += (data.width(rank as usize) + tax) as u64;
            data.mass.push(mass);
        }
        data
    }

    fn width(&self, i: usize) -> i128 {
        i128::from(self.bodies[i]) + if self.tax == 0 { ENTRY as i128 } else { 0 }
    }

    fn arrival(&self, i: usize) -> i128 {
        i128::from(self.mass[self.journal.ranks[i].arrival as usize])
    }

    fn first(&self, i: usize) -> bool {
        i == 0 || self.journal.ranks[i - 1].arrival > self.journal.ranks[i].arrival
    }

    // The longest legal prefix wins when only each run's cap is charged.
    // A direct terminal is the first frame that would overflow the pool.
    fn capacity(&self, staged: bool, physical: bool) -> usize {
        let (mut runs, mut payload, mut count) = (0, 0usize, 0usize);
        for (i, &body) in self.bodies.iter().enumerate() {
            if self.first(i) {
                count = 0;
                payload = 0;
            }
            runs += usize::from(count == 0);
            count += 1;
            payload += usize::from(body);
            let over = if physical {
                payload.div_ceil(PAGE) + (count * ENTRY).div_ceil(PAGE) > PAGES
            } else if self.tax == 0 {
                payload + count * ENTRY > SPACE as usize
            } else {
                payload + PAGE > SPACE as usize
            };
            if over {
                runs += usize::from(staged);
                count = usize::from(staged);
                payload = count * usize::from(body);
            }
        }
        runs
    }
}

struct Model<'a> {
    data: &'a Data<'a>,
    staged: bool,
}

impl Model<'_> {
    fn final_debit(&self, i: usize) -> i128 {
        if self.staged { self.data.width(i) } else { 0 }
    }

    fn point(&self, rate: i128) -> Evaluation {
        let data = self.data;
        let mut lines = VecDeque::<(Line, Option<i128>)>::with_capacity(LIMIT);
        let mut out = Evaluation::default();
        let tax = data.tax;
        let mut first = 0;
        while first < data.bodies.len() {
            let mut end = first + 1;
            while end < data.bodies.len() && !data.first(end) {
                end += 1;
            }
            let (mut w, mut area, mut fees) = (0, 0, 0);
            let (mut value, mut runs) = (0, 0);
            let (mut right, mut horizon) = (first, 0);
            for i in first..end {
                let x = data.width(i);
                let mass = data.arrival(i);
                let final_bytes = self.final_debit(i);
                let q = w + tax;
                let incoming = Line {
                    weight: w,
                    intercept: value + rate * (2 * (area - tax * mass) - fees + w * w + tax * tax),
                    start: i,
                    runs,
                };
                // The singleton costs one pair and has zero occupancy.
                value += SCALE;
                runs += 1;
                while lines
                    .front()
                    .is_some_and(|(l, _)| q + final_bytes - l.weight > SPACE)
                {
                    lines.pop_front();
                }
                let at = 2 * rate * (mass + q + final_bytes);
                while lines.len() >= 2 && lines[0].0.at(at) >= lines[1].0.at(at) {
                    lines.pop_front();
                }
                if let Some((line, _)) = lines.front() {
                    let cost =
                        2 * (q * mass - area) + fees + q * q + 2 * final_bytes * (x + tax + q);
                    let joined = SCALE + line.at(at) + rate * cost;
                    if joined < value {
                        value = joined;
                        runs = line.runs + 1;
                    }
                }
                // Only future terminals can consume the incoming start.
                if i + 1 < end {
                    while right < end && horizon + tax + self.final_debit(right) <= w + SPACE {
                        horizon += data.width(right);
                        right += 1;
                    }
                    let expires = (right < end).then(|| {
                        2 * rate * (data.arrival(right) + horizon + tax + self.final_debit(right))
                    });
                    while lines.len() >= 2 {
                        let (a, expiry) = lines[lines.len() - 2];
                        let b = lines.back().unwrap().0;
                        if !b.redundant(a, incoming)
                            || expiry.is_some_and(|z| incoming.at(z) > b.at(z))
                        {
                            break;
                        }
                        lines.pop_back();
                    }
                    lines.push_back((incoming, expires));
                    out.peak = out.peak.max(lines.len());
                }
                w += x;
                area += x * mass;
                fees += x * (x + 2 * tax);
            }
            out.value += value;
            out.runs += runs;
            lines.clear();
            first = end;
        }
        assert!(out.peak <= LIMIT);
        out
    }

    fn solve(&self) -> String {
        let tax = self.data.tax;
        let n = self.data.bodies.len();
        let cap = self.data.capacity(self.staged, true);
        let minimum = self.data.capacity(self.staged, false);
        let mass = self.data.mass.last().copied().unwrap_or(0);
        let debit = 2 * SPACE * i128::from(mass);
        let mut hi = ((n - minimum) as i128 * SCALE)
            .checked_div(debit)
            .unwrap_or(0);
        let (mut lo, mut rate, mut rounds, mut peak) = (1, 0, 0, 0);
        let mut value = minimum as i128 * SCALE;
        assert!(minimum <= cap && hi < 1 << 22);
        while lo <= hi {
            let p = (lo + hi) / 2;
            let step = self.point(p);
            let price = step.value - p * debit;
            peak = peak.max(step.peak);
            rounds += 1;
            if price > value {
                rate = p;
                value = price;
            }
            match price.cmp(&(SCALE * step.runs as i128)) {
                std::cmp::Ordering::Greater => lo = p + 1,
                std::cmp::Ordering::Less => hi = p - 1,
                std::cmp::Ordering::Equal => break,
            }
        }
        let lower = cap.max(((value + SCALE - 1) / SCALE) as usize);
        let staged = usize::from(self.staged);
        format!(
            "tax={tax} staged={staged} cap={cap} virtual={minimum} mass={mass} scale={SCALE} price={rate} value={value} lower={lower} rounds={rounds} peak={peak}"
        )
    }
}

pub(in super::super) fn summary(journal: &Journal, lengths: &[u16]) -> Vec<String> {
    let mut summaries = Vec::with_capacity(4);
    for tax in [0, PAGE as i128] {
        let data = Data::new(journal, lengths, tax);
        for staged in [false, true] {
            summaries.push(
                Model {
                    data: &data,
                    staged,
                }
                .solve(),
            );
        }
    }
    summaries
}
