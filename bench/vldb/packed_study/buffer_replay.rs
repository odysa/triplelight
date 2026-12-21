//! Standalone verifier for the binary POS journal. Only stdin and the
//! snapshot row count are inputs. No access to the store, engine or log.
mod writer_forecast;

use std::{
    collections::BTreeMap,
    io::{self, Read},
};

const SCENARIOS: [(&str, u64, u64); 6] = [
    ("unpriced", 0, 0),
    ("light", 100, 256),
    ("heavy", 1_000, 64),
    ("highcall", 1_000, 256),
    ("light_transfer", 100, 0),
    ("transfer", 1_000, 0),
];
const PAGE: usize = 256 << 10;

#[derive(Clone, Copy, Default)]
struct Frame {
    arrival: u32,
    local: u16,
    donor: u16,
    keys: u16,
    follows: bool,
    mask: u8,
}

fn decode(word: u64, arrival: u32, rows: usize) -> (usize, Frame) {
    let rank = (word & 0x7f_ffff) as usize;
    let local = ((word >> 23) & 8191) as u16;
    let keys = ((word >> 36) & 255) as u16 + 1;
    let follows = word & (1 << 44) != 0;
    let donor = ((word >> 45) & 16383) as u16;
    let mask = ((word >> 59) as u8) * 2 + u8::from(donor != 0);
    assert!(rank < rows.div_ceil(256), "out of range rank");
    let n = 256.min(rows - 256 * rank);
    assert!(
        (27..=27 + 24 * n).contains(&(local as usize)),
        "wrong inline length"
    );
    assert!(
        donor == 0 || (27..=12342).contains(&donor),
        "wrong donor length"
    );
    assert!(
        usize::from(keys) <= n && (!follows || rank != 0),
        "impossible key count"
    );
    for (i, &(_, q, c)) in SCENARIOS.iter().enumerate() {
        let price = q * u64::from(keys);
        let local_cost = u64::from(local) * (1000 + price);
        let shared_cost = 22 * (1000 + price) + price * (c + u64::from(donor));
        let choose = donor != 0 && shared_cost < local_cost;
        assert_eq!(mask & (1 << i) != 0, choose, "changed descriptor decision");
    }
    (
        rank,
        Frame {
            arrival,
            local,
            donor,
            keys,
            follows,
            mask,
        },
    )
}

struct Journal {
    order: Vec<u32>,
    ranks: Vec<Frame>,
}

impl Journal {
    fn read(mut bytes: impl Read, rows: usize) -> io::Result<Self> {
        let blocks = rows.div_ceil(256);
        assert!(blocks <= 1 << 23, "unrepresentable graph");
        let mut ranks = vec![Frame::default(); blocks];
        let mut order = Vec::with_capacity(blocks);
        let mut record = [0; 8];
        for arrival in 0..blocks {
            bytes.read_exact(&mut record)?;
            let (id, frame) = decode(u64::from_le_bytes(record), arrival as u32, rows);
            assert_eq!(ranks[id].local, 0, "duplicate rank");
            order.push(id as u32);
            ranks[id] = frame;
        }
        assert_eq!(bytes.read(&mut record)?, 0, "trailing bytes");
        Ok(Self { order, ranks })
    }

    fn widths(&self, mask: u8) -> Vec<u16> {
        self.ranks
            .iter()
            .map(|f| if mask & f.mask == 0 { f.local } else { 22 })
            .collect()
    }

    fn price(&self, mask: u8, scattered: bool) -> Cost {
        let mut out = Cost::default();
        let mut next = None;
        let mut remaining = 0;
        for frame in &self.ranks {
            let n = u64::from(frame.keys);
            let bytes = if frame.mask & mask != 0 {
                out.references += 1;
                out.requests += n;
                out.donor += n * u64::from(frame.donor);
                22
            } else {
                u64::from(frame.local)
            };
            out.stored += bytes;
            out.primary += bytes * n;
            let reuses =
                frame.follows && (!scattered || next == Some(frame.arrival)) && bytes <= remaining;
            out.extents += n - u64::from(reuses);
            if !reuses || n != 1 {
                remaining = PAGE as u64;
            }
            remaining -= bytes;
            next = Some(frame.arrival + 1);
        }
        out
    }

    fn original(&self, widths: &[u16]) -> usize {
        let mut body = 0;
        let mut count = 0;
        let mut previous = None;
        let mut runs = 0;
        for &rank in &self.order {
            let len = usize::from(widths[rank as usize]);
            if previous != Some(rank) || body + len > 192 << 10 || 36 * (count + 1) > 64 << 10 {
                body = 0;
                count = 0;
                runs += 1;
            }
            previous = Some(rank + 1);
            count += 1;
            body += len;
        }
        runs
    }

    /// Count joins that survive to their deadlines. No physical buffers,
    /// page assignment, directory, or original scheduling implementation.
    fn cascade(&self, widths: &[u16], cap: usize, limit: usize) -> (usize, usize) {
        let mut waiting = BTreeMap::new();
        let mut runs = self.order.len();
        let mut cuts = 0;
        for (now, &rank) in self.order.iter().enumerate() {
            let id = rank as usize;
            let previous = waiting.remove(&(now as u32));
            runs -= usize::from(previous.is_some());
            let used = previous.unwrap_or(0) + usize::from(widths[id]) + 36;
            assert!(used <= cap);
            if let Some(next) = self.ranks.get(id + 1)
                && next.arrival > now as u32
            {
                if used + usize::from(widths[id + 1]) + 36 > cap {
                    cuts += 1;
                } else {
                    assert!(waiting.insert(next.arrival, used).is_none());
                    if waiting.len() > limit {
                        waiting.pop_last();
                    }
                }
            }
        }
        assert!(waiting.is_empty());
        (runs, cuts)
    }

    fn forecast(&self, name: &str, mask: u8) {
        let widths = self.widths(mask);
        let initial = self.original(&widths);
        let mut best = (initial, 0);
        println!("pos_buffers scenario={name} slots=0 cap={PAGE} runs={initial} cuts=0");
        for k in [1, 2, 4, 8, 16, 32] {
            let cap = PAGE / k - 64;
            let (runs, cuts) = self.cascade(&widths, cap, k);
            best = best.min((runs, k));
            println!("pos_buffers scenario={name} slots={k} cap={cap} runs={runs} cuts={cuts}");
        }
        println!(
            "pos_choice scenario={name} slots={} runs={}",
            best.1, best.0
        );
    }
}

#[derive(Default)]
struct Cost {
    stored: u64,
    primary: u64,
    extents: u64,
    references: u64,
    donor: u64,
    requests: u64,
}

impl Cost {
    fn score(&self, q: u64, c: u64) -> u64 {
        (self.primary + self.donor + c * (self.extents + self.requests)) * q + 1000 * self.stored
    }

    fn report(&self, arm: &str, q: u64, c: u64) {
        let Self {
            stored,
            primary,
            extents,
            references,
            donor,
            requests,
        } = self;
        println!(
            "pos_cost arm={arm} stored={stored} primary={primary} extents={extents} references={references} donor={donor} requests={requests} score={}",
            self.score(q, c)
        );
    }
}

fn main() -> io::Result<()> {
    let rows: usize = std::env::args()
        .nth(1)
        .expect("row count required")
        .parse()
        .expect("integer count");
    let journal = Journal::read(io::stdin().lock(), rows)?;
    if let Some(option) = std::env::args().nth(2) {
        assert_eq!(std::env::args().count(), 3, "unexpected replay arguments");
        match option.as_str() {
            "--writers" => writer_forecast::report(&journal),
            "--departure" => writer_forecast::departures(&journal),
            "--admission" => writer_forecast::admission(&journal, false),
            "--admission-inline" => writer_forecast::admission(&journal, true),
            "--page-prices" => writer_forecast::page_prices(&journal, false),
            "--page-prices-inline" => writer_forecast::page_prices(&journal, true),
            _ => panic!("unknown replay option"),
        }
        return Ok(());
    }
    let baseline = journal.price(0, false);
    for (i, (name, q, c)) in SCENARIOS.into_iter().enumerate() {
        let ordered = journal.price(1 << i, false);
        let scatter = journal.price(1 << i, true);
        let accepts = |x: &Cost| q == 0 || x.score(q, c) < baseline.score(q, c);
        println!(
            "pos_price scenario={name} ordered={} scatter={}",
            accepts(&ordered),
            accepts(&scatter)
        );
        baseline.report("independent", q, c);
        scatter.report("scatter", q, c);
        ordered.report("ordered", q, c);
    }
    for (i, (name, _, _)) in SCENARIOS.into_iter().enumerate() {
        journal.forecast(name, 1 << i);
    }
    let donor = journal
        .ranks
        .iter()
        .map(|f| u64::from(f.donor))
        .sum::<u64>();
    let references = journal.ranks.iter().filter(|f| f.donor != 0).count();
    println!(
        "pos_verified rows={rows} references={references} donor={donor} payload={} blocks={}",
        baseline.stored,
        journal.ranks.len()
    );
    Ok(())
}
