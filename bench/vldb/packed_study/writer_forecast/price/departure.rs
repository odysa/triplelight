//! A capped lower envelope for simultaneously pricing retention and
//! departure volume. See docs/pos-departure-proof.md for the finite trace
//! identity and the visibility rule when old lines can expire.
use super::{ENTRY, Evaluation, Journal, Line, PAGE, VecDeque};

const SCALE: i128 = 1 << 46;
const MIN: usize = 22 + ENTRY;
const WINDOW: usize = PAGE / MIN;

#[derive(Clone, Copy)]
enum Mode {
    Bytes,
    Quadratic,
    Terminal,
}

impl Mode {
    fn name(self) -> &'static str {
        match self {
            Self::Bytes => "bytes",
            Self::Quadratic => "quadratic",
            Self::Terminal => "terminal",
        }
    }
}

fn gcd(mut x: usize, mut y: usize) -> usize {
    while y > 0 {
        (x, y) = (y, x % y);
    }
    x
}

fn weight(n: u16) -> i128 {
    i128::from(n) + ENTRY as i128
}

struct Problem<'a> {
    journal: &'a Journal,
    lengths: &'a [u16],
    capacity: usize,
    budget: i128,
}

impl<'a> Problem<'a> {
    fn continuation(&self, i: usize) -> bool {
        let ranks = &self.journal.ranks;
        ranks
            .get(i + 1)
            .is_some_and(|f| f.arrival > ranks[i].arrival)
    }

    fn new(journal: &'a Journal, lengths: &'a [u16]) -> Self {
        assert_eq!(journal.ranks.len(), lengths.len());
        let mut problem = Self {
            journal,
            lengths,
            capacity: 0,
            budget: 0,
        };
        let mut divisor = 0;
        let mut used = 0;
        for (i, &n) in lengths.iter().enumerate() {
            let w = ENTRY + usize::from(n);
            assert!((MIN..=6207).contains(&w));
            divisor = gcd(divisor, w);
            if i == 0 || !problem.continuation(i - 1) || used + w > PAGE {
                problem.capacity += 1;
                used = 0;
            }
            used += w;
        }
        divisor = divisor.max(1);
        problem.budget = (PAGE / divisor * divisor) as i128;
        problem
    }

    fn cumulative(&self, mode: Mode) -> Vec<u64> {
        let mut prefix = 0;
        self.journal
            .order
            .iter()
            .map(|&rank| {
                let i = rank as usize;
                if !matches!(mode, Mode::Terminal) || self.continuation(i) {
                    prefix += u64::from(self.lengths[i]) + ENTRY as u64;
                }
                prefix
            })
            .collect()
    }
}

struct Price<'a> {
    cumulative: &'a [u64],
    rate: i128,
    square: i128,
}

impl Price<'_> {
    fn arrival(&self, journal: &Journal, i: usize) -> i128 {
        2 * self.rate * i128::from(self.cumulative[journal.ranks[i].arrival as usize])
    }

    fn evaluate(&self, problem: &Problem<'_>) -> Evaluation {
        let mut lines = VecDeque::<(Line, Option<i128>)>::with_capacity(WINDOW);
        let mut out = Evaluation::default();
        let mut start = 0;
        while start < problem.lengths.len() {
            let mut end = start + 1;
            while problem.continuation(end - 1) {
                end += 1;
            }
            let (mut right, mut horizon) = (start, 0);
            let (mut w, mut charged, mut value, mut runs) = (0, 0, 0, 0);
            for i in start..end {
                // horizon is W_right. A line starting at i expires at
                // the first query including a record beyond its run cap.
                while right < end && horizon + weight(problem.lengths[right]) <= w + problem.budget
                {
                    horizon += weight(problem.lengths[right]);
                    right += 1;
                }
                let width = weight(problem.lengths[i]);
                while lines
                    .front()
                    .is_some_and(|(l, _)| w + width > l.weight + problem.budget)
                {
                    lines.pop_front();
                }
                let incoming = Line {
                    weight: w,
                    intercept: value + charged + self.square * w * w,
                    start: i,
                    runs,
                };
                let expires = (right < end)
                    .then(|| self.arrival(problem.journal, right) + 2 * self.square * horizon);
                while lines.len() >= 2 {
                    let (a, expiry) = lines[lines.len() - 2];
                    let b = lines.back().unwrap().0;
                    if !b.redundant(a, incoming) || expiry.is_some_and(|x| incoming.at(x) > b.at(x))
                    {
                        break;
                    }
                    lines.pop_back();
                }
                lines.push_back((incoming, expires));
                out.peak = out.peak.max(lines.len());
                let x = self.arrival(problem.journal, i);
                let at = x + 2 * self.square * w;
                while lines.len() >= 2 && lines[0].0.at(at) >= lines[1].0.at(at) {
                    lines.pop_front();
                }
                w += width;
                charged += width * (x - self.square * width);
                value =
                    SCALE + lines[0].0.at(at) + w * x - charged + self.square * w * (w - 2 * width);
                runs = lines[0].0.runs + 1;
            }
            out.value += value;
            out.runs += runs;
            lines.clear();
            start = end;
        }
        assert!(out.peak <= WINDOW);
        out
    }
}

pub(in super::super) fn report(journal: &Journal, lengths: &[u16], name: &str) {
    let problem = Problem::new(journal, lengths);
    let capacity = problem.capacity;
    let budget = problem.budget;
    for mode in [Mode::Bytes, Mode::Quadratic, Mode::Terminal] {
        let cumulative = problem.cumulative(mode);
        let mass = cumulative.last().copied().unwrap_or(0);
        let debit = 2 * budget * i128::from(mass);
        let mut lo = 1;
        let mut hi = ((lengths.len() - capacity) as i128 * SCALE)
            .checked_div(debit)
            .unwrap_or(0);
        assert!(hi < 1 << 22);
        let (mut value, mut price, mut rounds, mut peak) = (capacity as i128 * SCALE, 0, 0, 0);
        while lo <= hi {
            let rate = (lo + hi) / 2;
            let square = if matches!(mode, Mode::Bytes) { 0 } else { rate };
            let step = Price {
                cumulative: &cumulative,
                rate,
                square,
            }
            .evaluate(&problem);
            let score = step.value - rate * debit;
            peak = peak.max(step.peak);
            rounds += 1;
            if score > value {
                value = score;
                price = rate;
            }
            match score.cmp(&(SCALE * step.runs as i128)) {
                std::cmp::Ordering::Greater => lo = rate + 1,
                std::cmp::Ordering::Less => hi = rate - 1,
                std::cmp::Ordering::Equal => break,
            }
        }
        let lower = (value + SCALE - 1) / SCALE;
        let mode = mode.name();
        println!(
            "output_departure scenario={name} mode={mode} capacity={capacity} budget={budget} mass={mass} scale={SCALE} price={price} value={value} lower={lower} rounds={rounds} peak={peak}"
        );
    }
}
