//! Controlled reverse probes. Standard input is the *complete* independent
//! sorted answer as little-endian u64 subject IDs. Neither its length nor the
//! page stop is passed to the access method. See the accompanying ledger.
#![deny(unsafe_op_in_unsafe_fn)]
#[path = "prefix_compare/clock.rs"]
mod clock;
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;

use clock::Timer;
use contract::{Index, Work};
use std::fs::File;
use std::io::{self, BufReader, Read};
use succinct::Relation;

fn invalid(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, message)
}

const METHODS: [&str; 7] = [
    "off",
    "carry",
    "pull",
    "paid",
    "quarter",
    "tree",
    "tree-quarter",
];

struct Request {
    image: String,
    n: u32,
    grant: u64,
    key: [u64; 2],
    hits: usize,
    stops: Vec<usize>,
    measure: bool,
    tree: bool,
}

impl Request {
    fn parse(args: &[String]) -> io::Result<Self> {
        let [image, n, grant, o, p, hits, stops, run] = args else {
            return Err(invalid(
                "expected IMAGE N GRANT_BYTES O P HITS STOPS proof|measure|proof-tree|measure-tree",
            ));
        };
        let number = |s: &str| s.parse::<u64>().map_err(|_| invalid("expected u64"));
        let n = u32::try_from(number(n)?).map_err(|_| invalid("unsupported graph size"))?;
        let hits = number(hits)? as usize;
        if stops.len() > 1024 || hits > n as usize {
            return Err(invalid("invalid answer dimensions"));
        }
        let stops = stops
            .split(',')
            .map(|s| number(s).map(|n| n as usize))
            .collect::<io::Result<Vec<_>>>()?;
        if stops.is_empty()
            || stops.len() > 64
            || (hits != 0 && stops[0] == 0)
            || stops.last() != Some(&hits)
            || !stops.windows(2).all(|x| x[0] < x[1])
        {
            return Err(invalid(
                "expected increasing stops ending at the full cardinality",
            ));
        }
        let (measure, tree) = match run.as_str() {
            "proof" => (false, false),
            "measure" => (true, false),
            "proof-tree" => (false, true),
            "measure-tree" => (true, true),
            _ => return Err(invalid("unknown run type")),
        };
        Ok(Self {
            image: image.clone(),
            n,
            grant: number(grant)?,
            key: [number(o)?, number(p)?],
            hits,
            stops,
            measure,
            tree,
        })
    }

    fn load(&self, read: &mut dyn Read) -> io::Result<(Relation, Vec<u64>, usize)> {
        let mut image = File::open(&self.image)?;
        let bytes = image.metadata()?.len() as usize;
        let reserve = self.hits as u64 * 8 + (1 << 20);
        let budget = self
            .grant
            .checked_sub(reserve)
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let rel = Relation::open_reader(&mut image, bytes, budget)?;
        if rel.count([0, 1, 2], &[], &mut Work::default()) != u64::from(self.n) {
            return Err(invalid("wrong distinct graph size"));
        }
        let mut expected = Vec::new();
        expected
            .try_reserve_exact(self.hits)
            .map_err(|_| io::ErrorKind::OutOfMemory)?;
        for _ in 0..self.hits {
            let mut word = [0u8; 8];
            read.read_exact(&mut word)?;
            let s = u64::from_le_bytes(word);
            if expected.last().is_some_and(|last| *last >= s) {
                return Err(invalid("reference is not strictly increasing"));
            }
            expected.push(s);
        }
        if read.read(&mut [0u8; 1])? != 0 {
            return Err(invalid("trailing reference data"));
        }
        Ok((rel, expected, bytes))
    }
}

#[derive(Clone, Copy, Default, Debug, PartialEq, Eq)]
struct Ledger {
    work: Work,
    trace: [u64; 11],
}

struct Panel<'a> {
    index: &'a Relation,
    req: &'a Request,
    expected: &'a [u64],
}

impl Panel<'_> {
    fn run(&self, mode: &str, stop: usize) -> io::Result<(Ledger, [u64; 2])> {
        let mut seen = 0;
        let mut valid = true;
        let [o, p] = self.req.key;
        let mut sink = |triple| {
            valid = self
                .expected
                .get(seen)
                .is_some_and(|&s| triple == [s, p, o]);
            seen += 1;
            valid && (stop == self.expected.len() || seen < stop)
        };
        let mut w = Work::default();
        let timer = Timer::start(self.req.measure && mode != "public")?;
        let trace = if mode == "public" {
            self.index
                .visit([2, 1, 0], &[o, p], 0, None, &mut w, &mut sink);
            [0; 11]
        } else {
            self.index
                .reverse_probe([o, p], (0, None), mode, &mut w, &mut sink)
                .ok_or_else(|| invalid("unsupported reverse image"))?
        };
        let times = timer.elapsed()?;
        if !valid || seen != stop || w.decoded != seen as u64 {
            return Err(invalid("wrong ordered reverse answer or interruption"));
        }
        Ok((Ledger { work: w, trace }, times))
    }

    fn record(&self, stop: usize) -> io::Result<()> {
        let public = self.run("public", stop)?.0.work;
        let mut trial = [Ledger::default(); METHODS.len()];
        let count = if self.req.tree { METHODS.len() } else { 5 };
        for pass in 0..=usize::from(self.req.measure) {
            for j in 0..count {
                let i = if pass == 0 { j } else { count - 1 - j };
                let name = METHODS[i];
                let (ledger, [wall, cpu]) = self.run(name, stop)?;
                if pass == 0 {
                    trial[i] = ledger;
                } else if trial[i] != ledger {
                    return Err(invalid("nonrepeatable work"));
                }
                let w = ledger.work;
                let beta = match name {
                    "paid" | "tree" => 1,
                    "quarter" | "tree-quarter" => 4,
                    _ => 0,
                };
                if (name == "off" && w != public)
                    || ledger.trace[1] != self.req.hits as u64
                    || beta * w.read_bytes > (beta + 1) * public.read_bytes
                {
                    return Err(invalid("public control, support or payment mismatch"));
                }
                println!(
                    concat!(
                        "{{\"mode\":\"{}\",\"limit\":{},\"pass\":{},\"reads\":{},",
                        "\"decoded\":{},\"sorted\":{},\"buffered\":{},\"receipt\":{:?},",
                        "\"wall_ns\":{},\"cpu_ns\":{}}}"
                    ),
                    name,
                    stop,
                    pass,
                    w.read_bytes,
                    w.decoded,
                    w.sorted,
                    w.buffered,
                    ledger.trace,
                    wall,
                    cpu
                );
            }
        }
        Ok(())
    }
}

fn main() -> io::Result<()> {
    if std::env::vars_os().any(|(key, _)| key.to_string_lossy().starts_with("TL_SUCCINCT_")) {
        return Err(invalid(
            "unset TL_SUCCINCT_* variables for same-image comparison",
        ));
    }
    let req = Request::parse(&std::env::args().skip(1).collect::<Vec<_>>())?;
    let (index, expected, bytes) = req.load(&mut BufReader::new(io::stdin().lock()))?;
    let panel = Panel {
        index: &index,
        req: &req,
        expected: &expected,
    };
    println!(
        concat!(
            "{{\"image\":{},\"grant\":{},\"distinct\":{},\"key\":{:?},",
            "\"expected\":{},\"tape_bytes\":{}}}"
        ),
        bytes,
        req.grant,
        req.n,
        req.key,
        req.hits,
        8 * expected.len()
    );
    for &stop in &req.stops {
        panel.record(stop)?;
    }
    Ok(())
}
