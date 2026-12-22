//! Compare an OPS or fixed-P POS traversal to a strict external tape.
//! Input rows are u64 little-endian [S,P,O] sorted on (O,P,S).
#![deny(unsafe_op_in_unsafe_fn)]
#[path = "prefix_compare/clock.rs"]
mod clock;
#[path = "../contract.rs"]
pub mod contract;
#[path = "mod.rs"]
pub mod succinct;

use clock::Timer;
use contract::{Index, Triple, Work};
use std::fs::File;
use std::io::{self, BufReader, Read};
use succinct::Relation;

fn invalid(reason: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

fn number(text: &str) -> io::Result<u64> {
    text.parse().map_err(|_| invalid("invalid integer"))
}

fn list(text: &str) -> io::Result<Vec<usize>> {
    if text.len() > 1024 {
        return Err(invalid("argument too long"));
    }
    let values = text
        .split(',')
        .map(|x| {
            number(x).and_then(|v| {
                u32::try_from(v)
                    .map(|x| x as usize)
                    .map_err(|_| invalid("cap out of range"))
            })
        })
        .collect::<io::Result<Vec<_>>>()?;
    if values.is_empty() || values.len() > 32 || values.windows(2).any(|v| v[0] >= v[1]) {
        return Err(invalid("expected increasing caps"));
    }
    Ok(values)
}

struct Tape {
    graph: Relation,
    key: Option<u64>,
    query: u64,
    rows: Vec<Triple>,
}

impl Tape {
    fn load(path: &str, n: u64, key: Option<u64>, count: usize, grant: u64) -> io::Result<Self> {
        let mib =
            std::env::var("TL_SUCCINCT_SWEEP_MIB").map_err(|_| invalid("missing query grant"))?;
        let query = number(&mib)?
            .checked_mul(1 << 20)
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let mut file = File::open(path)?;
        let bytes = file.metadata()?.len();
        let reserve = query
            .checked_add((count as u64) * 24 + (1 << 20))
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let allowed = grant
            .checked_sub(reserve)
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let graph = Relation::open_reader(&mut file, bytes as usize, allowed)?;
        if graph.count([0, 1, 2], &[], &mut Work::default()) != n {
            return Err(invalid("wrong distinct count"));
        }
        let mut input = BufReader::new(io::stdin().lock());
        let mut rows = Vec::new();
        rows.try_reserve_exact(count)
            .map_err(|_| io::ErrorKind::OutOfMemory)?;
        let mut previous = None;
        for _ in 0..count {
            let mut row = [0; 3];
            for x in &mut row {
                let mut buf = [0; 8];
                input.read_exact(&mut buf)?;
                *x = u64::from_le_bytes(buf);
            }
            let [s, p, o] = row;
            if key.is_some_and(|id| p != id) || previous.is_some_and(|prev| prev >= [o, p, s]) {
                return Err(invalid("reference violates predicate or strict OPS order"));
            }
            previous = Some([o, p, s]);
            rows.push(row);
        }
        if input.read(&mut [0; 1])? != 0 {
            return Err(invalid("trailing reference bytes"));
        }
        Ok(Self {
            graph,
            key,
            query,
            rows,
        })
    }

    fn preflight(&self, cap: usize) -> io::Result<usize> {
        let refuse = |grant| {
            let mut w = Work::default();
            let mut leaked = false;
            let trace = self
                .graph
                .monotone_probe(self.key, cap, grant, &mut w, &mut |_| {
                    leaked = true;
                    false
                })
                .ok_or_else(|| invalid("unsupported layout or predicate"))?;
            if trace[5] != 0
                || leaked
                || (w.decoded, w.sorted, w.buffered) != (0, 0, 0)
                || trace[0] != self.rows.len() as u64
            {
                return Err(invalid("refusal violated budget or count"));
            }
            Ok(trace[2])
        };
        let bytes = refuse(0)?;
        if bytes == 0 || bytes > self.query || refuse(bytes as usize - 1)? != bytes {
            return Err(invalid("insufficient grant or nondeterministic admission"));
        }
        Ok(bytes as usize)
    }

    fn run(&self, limit: usize, method: Option<(usize, usize)>, measure: bool) -> io::Result<Work> {
        let mut w = Work::default();
        let mut seen = 0;
        let mut valid = true;
        let mut sink = |row| {
            valid = self.rows.get(seen) == Some(&row);
            seen += 1;
            valid && (limit == self.rows.len() || seen < limit)
        };
        let timer = Timer::start(measure)?;
        let trace = if let Some((cap, grant)) = method {
            self.graph
                .monotone_probe(self.key, cap, grant, &mut w, &mut sink)
                .ok_or_else(|| invalid("admission failed"))?
        } else {
            let order = if self.key.is_some() {
                [1, 2, 0]
            } else {
                [2, 1, 0]
            };
            self.graph
                .visit(order, self.key.as_slice(), 0, None, &mut w, &mut sink);
            [0; 31]
        };
        let [wall, cpu] = timer.elapsed()?;
        if seen != limit || w.decoded != limit as u64 || !valid {
            return Err(invalid("answer mismatch"));
        }
        if let Some((cap, grant)) = method {
            let base = if std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() == Ok("packed") {
                trace[4]
            } else {
                4 * trace[1]
            };
            if trace[2] != grant as u64
                || trace[5] != 1
                || trace[11] != cap as u64
                || trace[13] > trace[0]
                || trace[14] > w.read_bytes
                || trace[17] > w.read_bytes
                || trace[20] > trace[19]
                || (trace[21] > 0 && base + trace[20] > trace[3])
                || trace[22] + trace[29] > w.read_bytes
                || trace[28] > limit as u64
                || (trace[16] != 0 && trace[16] != limit as u64)
                || trace[10] != u64::from(limit == self.rows.len())
                || trace[3].max(trace[4] + trace[6]) + (64 << 10) > trace[2]
            {
                return Err(invalid("cost mismatch"));
            }
        }
        let label = if method.is_some() {
            "compressed"
        } else {
            "public"
        };
        let subtree = if std::env::var_os("TL_SUCCINCT_MONOTONE_SUBTREE").is_some()
            || std::env::var_os("TL_SUCCINCT_MONOTONE_ARENA").is_some()
        {
            format!(r#","subtree":{:?}"#, &trace[12..16])
        } else {
            String::new()
        };
        let owner = match std::env::var("TL_SUCCINCT_MONOTONE_OWNERS").as_deref() {
            Ok("direct") => format!(r#","owner":{:?}"#, &trace[16..18]),
            Ok("stream") => format!(r#","source":{:?}"#, &trace[18..22]),
            Ok("packed") => format!(
                r#","source":{:?},"packed":{:?}"#,
                &trace[18..22],
                &trace[22..31]
            ),
            _ => String::new(),
        };
        let trace = &trace[..12];
        println!(
            r#"{{"mode":"{label}","limit":{limit},"reads":{},"buffered":{},"sorted":{},"decoded":{},"receipt":{trace:?},"cpu_ns":{cpu},"wall_ns":{wall}{subtree}{owner}}}"#,
            w.read_bytes, w.buffered, w.sorted, w.decoded
        );
        Ok(w)
    }
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    let [path, n, grant, predicate, count, caps, limits, run] = args.as_slice() else {
        return Err(invalid(
            "expected IMAGE N TOTAL_GRANT_BYTES P_OR_ALL COUNT CAPS STOPS proof|measure",
        ));
    };
    let n = number(n)?;
    let count = number(count)? as usize;
    let key = match predicate.as_str() {
        "all" => None,
        id => Some(number(id)?),
    };
    let measure = match run.as_str() {
        "proof" => false,
        "measure" => true,
        _ => return Err(invalid("unknown run")),
    };
    let stops = list(limits)?;
    let caps = list(caps)?;
    if n > u32::MAX as u64
        || count > n as usize
        || stops[0] == 0
        || stops.last() != Some(&count)
        || (key.is_none() && count != n as usize)
    {
        return Err(invalid("invalid cardinality or stops"));
    }
    let data = Tape::load(path, n, key, count, number(grant)?)?;
    let choices = caps
        .into_iter()
        .map(|cap| Ok((cap, data.preflight(cap)?)))
        .collect::<io::Result<Vec<_>>>()?;
    let selected = std::env::var("TL_SUCCINCT_MONOTONE")
        .ok()
        .map(|s| number(&s))
        .transpose()?;
    if selected.is_some_and(|k| !choices.iter().any(|&(cap, _)| cap as u64 == k)) {
        return Err(invalid("public switch absent from direct choices"));
    }
    for limit in stops {
        let public = data.run(limit, None, measure)?;
        for &method in &choices {
            let work = data.run(limit, Some(method), measure)?;
            if selected == Some(method.0 as u64) && work != public {
                return Err(invalid("public path diverges from probe"));
            }
        }
    }
    Ok(())
}
