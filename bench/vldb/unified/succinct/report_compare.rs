//! Replay interrupted and complete SPO/PSO scans of one immutable image.
//! Supply a strict physical-order tape. The sink alone sees its page end.
#![deny(unsafe_op_in_unsafe_fn)]
#[path = "prefix_compare/clock.rs"]
mod clock;
#[path = "../contract.rs"]
pub mod contract;
#[path = "prefix_compare/input.rs"]
mod input;
#[path = "mod.rs"]
pub mod succinct;

use clock::Timer;
use contract::{Index, Order, Triple, Work};
use input::{census, Oracle, Request, BUFFER};
use std::fs::File;
use std::io::{self, BufReader};
use succinct::Relation;

fn invalid(why: impl Into<String>) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, why.into())
}

enum Checkpoint {
    Group,
    Callback,
    Remaining,
    Fit,
}

impl Checkpoint {
    fn arm<'a>(&self, policy: &'a str) -> &'a str {
        match (self, policy) {
            (Self::Callback, "match") => "callback",
            (Self::Callback, "quarter") => "callback-quarter",
            (Self::Remaining, "match") => "remaining",
            (Self::Remaining, "quarter") => "remaining-quarter",
            (Self::Fit, "match") => "fit",
            (Self::Fit, "quarter") => "fit-quarter",
            _ => policy,
        }
    }
    fn fields(&self, row: &Receipt) -> String {
        match self {
            Self::Group => String::new(),
            Self::Callback => format!("\"events\":{:?},", row.events),
            Self::Remaining | Self::Fit => {
                format!("\"events\":{:?},\"range\":{:?},", row.events, row.range)
            }
        }
    }
}

struct Panel<'a> {
    rel: &'a Relation,
    req: &'a Request,
    tape: &'a Oracle,
    source: &'a str,
    roles: &'a str,
    scratch: usize,
    checkpoint: Checkpoint,
}

#[derive(Default, Debug, PartialEq, Eq, Clone, Copy)]
struct Receipt {
    work: Work,
    trace: [u64; 28],
    buy: [u64; 12],
    roles: [u64; 12],
    events: [u64; 4],
    range: [u64; 9],
}

impl Panel<'_> {
    fn visit(&self, limit: usize, window: &str, policy: &str) -> io::Result<(Receipt, [u64; 2])> {
        let expected = self.tape.page(limit);
        let exhausted = self.req.full && self.tape.matches <= limit;
        let mut seen = 0;
        let mut mismatch = None;
        let mut work = Work::default();
        let policy = self.checkpoint.arm(policy);
        let timer = Timer::start(self.req.measure)?;
        let ((trace, buy, roles, events), range) = self
            .rel
            .remaining_probe(
                self.req.order,
                self.req.prefix.as_slice(),
                (self.source, window, policy, self.roles, self.scratch),
                &mut work,
                &mut |triple| {
                    let key = self.req.order.map(|j| triple[j]);
                    if Some(&key) != expected.get(seen) {
                        mismatch = Some(key);
                        return false;
                    }
                    seen += 1;
                    exhausted || seen < expected.len()
                },
            )
            .ok_or_else(|| invalid("reader refused this image or policy"))?;
        let times = timer.elapsed()?;
        if mismatch.is_some() || seen != expected.len() || work.decoded != seen as u64 {
            return Err(invalid(format!(
                "{window}/{policy} {limit}: delivered {seen}, mismatch {mismatch:?}"
            )));
        }
        Ok((
            Receipt {
                work,
                trace,
                buy,
                roles,
                events,
                range,
            },
            times,
        ))
    }

    fn packet(&self, limit: usize, window: &str) -> io::Result<()> {
        let expected = self.tape.page(limit);
        let (groups, predicates) = census(self.req.order, expected);
        let mut base = None;
        let arms = ["off", "eager", "match", "quarter"];
        let passes = if self.req.measure { 2 } else { 1 };
        let mut previous = [Receipt::default(); 4];
        for pass in 0..passes {
            for step in 0..arms.len() {
                let slot = if pass == 0 {
                    step
                } else {
                    arms.len() - step - 1
                };
                let mode = arms[slot];
                let (row, [wall, cpu]) = self.visit(limit, window, mode)?;
                if pass == 0 {
                    previous[slot] = row;
                } else if previous[slot] != row {
                    return Err(invalid("nondeterministic reporting work"));
                }
                let w = row.work;
                let b = row.buy;
                let r = base.get_or_insert(w.read_bytes);
                if row.trace[7] > self.scratch as u64
                    || row.trace[8] != groups
                    || b[1] > b[0]
                    || b[2] > *r
                    || w.read_bytes > *r + b[1]
                    || (mode == "match" && w.read_bytes > 2 * *r)
                    || (mode == "quarter" && 4 * w.read_bytes > 5 * *r)
                {
                    return Err(invalid(format!("{mode} {limit} control {r} {row:?}")));
                }
                let extra = self.checkpoint.fields(&row);
                println!(
                    concat!(
                        "{{\"limit\":{},\"pass\":{},\"window\":\"{}\",\"buy\":\"{}\",",
                        "\"rows\":{},\"groups\":{},\"predicates\":{},\"reads\":{},",
                        "\"sorted\":{},\"buffered\":{},\"trace\":{:?},\"offer\":{:?},\"roles\":{:?},",
                        "{}\"wall_ns\":{},\"cpu_ns\":{}}}"
                    ),
                    limit,
                    pass,
                    window,
                    mode,
                    w.decoded,
                    groups,
                    predicates,
                    w.read_bytes,
                    w.sorted,
                    w.buffered,
                    row.trace,
                    row.buy,
                    row.roles,
                    extra,
                    wall,
                    cpu
                );
            }
        }
        Ok(())
    }
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let source = args
        .next()
        .ok_or_else(|| invalid("expected seeded or staged"))?;
    if !matches!(source.as_str(), "seeded" | "staged") {
        return Err(invalid("unknown source"));
    }
    for name in [
        "TL_SUCCINCT_LIVE",
        "TL_SUCCINCT_ROUTING",
        "TL_SUCCINCT_ENVELOPE",
    ] {
        if std::env::var_os(name).is_some() {
            return Err(invalid(format!("unset {name}")));
        }
    }
    let req = Request::parse(&args.collect::<Vec<_>>())?;
    let mut image = File::open(&req.image)?;
    let length = image.metadata()?.len() as usize;
    let budget = req.budget(length)?;
    // Staged uses the research detached reader. Reserve the byte slice
    // separately. Its vector headers are outside the scratch guarantee.
    let (rel, scratch) = if source == "seeded" {
        (
            Relation::open_reader(&mut image, length, budget.opener)?,
            budget.scratch,
        )
    } else {
        let scratch = budget
            .scratch
            .checked_sub(length)
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let bytes = std::fs::read(&req.image)?;
        if bytes.len() != length {
            return Err(invalid("image length changed"));
        }
        (Relation::open(&bytes)?, scratch)
    };
    // Restrict mutable traversal scratch independently of the reader,
    // immutable image and reference tape. Never raise the outer grant.
    let scratch = match std::env::var("TL_SUCCINCT_QUERY_BYTES") {
        Err(std::env::VarError::NotPresent) => scratch,
        Ok(s) => s
            .parse::<usize>()
            .ok()
            .filter(|&bytes| bytes > 0 && bytes <= scratch)
            .ok_or_else(|| invalid("invalid inner scratch allowance"))?,
        _ => return Err(invalid("invalid inner scratch allowance")),
    };
    let size = rel.size();
    if length as u64 != size.payload + size.navigation + size.framing + size.replicas
        || req.n as u64 != rel.count(req.order, &[], &mut Work::default())
    {
        return Err(invalid("wrong declared size or cardinality"));
    }
    let tape = Oracle::load(
        &req,
        &mut BufReader::with_capacity(BUFFER, io::stdin().lock()),
    )?;
    println!(
        concat!(
            "{{\"source\":\"{}\",\"order\":\"{}\",\"image\":{},\"grant\":{},",
            "\"scratch\":{},\"reference\":{},\"matches\":{}}}"
        ),
        source, req.name, length, req.grant, scratch, budget.reference, tape.matches
    );
    let roles = std::env::var("TL_SUCCINCT_ROLE").unwrap_or_else(|_| "off".into());
    let checkpoint = match std::env::var("TL_SUCCINCT_CHECKPOINT").as_deref() {
        Err(std::env::VarError::NotPresent) | Ok("off") => Checkpoint::Group,
        Ok("callback") => Checkpoint::Callback,
        Ok("remaining") => Checkpoint::Remaining,
        Ok("fit") => Checkpoint::Fit,
        _ => return Err(invalid("unknown checkpoint policy")),
    };
    let panel = Panel {
        checkpoint,
        roles: &roles,
        rel: &rel,
        req: &req,
        tape: &tape,
        source: &source,
        scratch,
    };
    for &limit in &req.limits {
        if source == "seeded" {
            panel.packet(limit, "off")?
        }
        panel.packet(limit, "refund")?;
    }
    Ok(())
}
