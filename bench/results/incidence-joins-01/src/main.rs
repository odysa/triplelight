//! Standalone experiment over a fixed dictionary of opaque RDF term IDs.
#![forbid(unsafe_code)]
mod aligned;
mod contract;
mod incidence;
mod index;
mod limits;
mod publish;
use limits::Limits;
#[cfg(test)]
mod checks;
mod overlap;
mod packed;
mod pair;
mod paircli;
mod reduce;
mod ring;
mod ringcli;
mod scan;

use index::{Facts, Image};
use std::{
    env,
    io::{self, Write},
    path::Path,
    time::Instant,
};
type Result<T> = io::Result<T>;
fn invalid(reason: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}
fn ensure(test: bool, reason: &str) -> Result<()> {
    if test { Ok(()) } else { Err(invalid(reason)) }
}
fn integer(s: &str) -> Result<u64> {
    s.parse().map_err(|_| invalid("expected unsigned integer"))
}

fn build(limits: Limits, policy: &str, source: &str, target: &str, coder: &str) -> Result<()> {
    let codec = packed::Codec::parse(coder)?;
    let start = Instant::now();
    let (read_ns, image) = if policy == "dual-stars" {
        let batch = aligned::Builder::ingest(Path::new(source), limits)?;
        (start.elapsed().as_nanos(), batch.finish(codec))
    } else {
        let facts = index::input(Path::new(source), limits)?;
        (
            start.elapsed().as_nanos(),
            Image::write(&facts, policy, codec)?,
        )
    };
    let data = image.encode(limits.bytes)?;
    let packed_ns = start.elapsed().as_nanos();
    publish::image(target, &data)?;
    let end = start.elapsed().as_nanos();
    println!(
        "build\tlayout={policy}\tcodec={coder}\tread_ns={read_ns}\tconstruct_ns={}\twrite_sync_ns={}\ttotal_ns={end}",
        packed_ns - read_ns,
        end - packed_ns
    );
    image.describe();
    Ok(())
}

fn open(path: &str, limits: Limits) -> Result<Image> {
    let start = Instant::now();
    let data = limits.load(path)?;
    let image = Image::admit(&data, limits)?;
    drop(data);
    println!("open\tvalidated_ns={}", start.elapsed().as_nanos());
    image.describe();
    Ok(image)
}

fn dump(limits: Limits, path: &str, order: &str, target: &str, prefix: &[String]) -> Result<()> {
    let image = open(path, limits)?;
    let prefix = prefix
        .iter()
        .map(|p| integer(p))
        .collect::<Result<Vec<_>>>()?;
    if target == "-" {
        stream(&image, order, &prefix, None)
    } else {
        publish::commit(target, |out| stream(&image, order, &prefix, Some(out)))
    }
}
fn stream(
    image: &Image,
    order: &str,
    prefix: &[u64],
    mut file: Option<&mut io::BufWriter<std::fs::File>>,
) -> Result<()> {
    let mut last = None;
    let start = Instant::now();
    let stats = scan::walk(image, order, prefix, |row| {
        ensure(last.is_none_or(|prev| prev < row), "scan disorder")?;
        ensure(row.starts_with(prefix), "wrong prefix")?;
        last = Some(row);
        if let Some(out) = file.as_mut() {
            for v in row {
                out.write_all(&v.to_le_bytes())?
            }
        }
        Ok(())
    })?;
    if let Some(out) = file.as_mut() {
        out.flush()?
    }
    println!(
        "scan\torder={order}\trows={}\truns={}\tmax_fibers={}\tns={}",
        stats.rows,
        stats.runs,
        stats.max_open,
        start.elapsed().as_nanos()
    );
    Ok(())
}

fn flat(facts: &Facts, query: [u64; 3]) -> [Vec<contract::Cell>; 3] {
    query.map(|p| {
        facts
            .get(&p)
            .into_iter()
            .flatten()
            .map(|&(x, y)| contract::Cell(x, y, 1))
            .collect()
    })
}

fn measure(limits: Limits, strategy: &str, path: &str, q: [u64; 3], repeats: u64) -> Result<()> {
    ensure(repeats > 0, "at least one call required")?;
    let (image, rows) = match strategy {
        "flat" => {
            let start = Instant::now();
            let facts = index::input(Path::new(path), limits)?;
            limits.check(q.iter().filter_map(|p| facts.get(p)).map(Vec::len).sum())?;
            let rows = flat(&facts, q);
            drop(facts);
            println!("raw\tprepare_ns={}", start.elapsed().as_nanos());
            (None, rows)
        }
        "factor" | "split" | "either" => (Some(open(path, limits)?), Default::default()),
        _ => return Err(invalid("unknown contraction")),
    };
    for trial in 0..repeats {
        let start = Instant::now();
        let (owned, stats) = match &image {
            Some(img) => overlap::factors(img, q)?,
            None => (Default::default(), overlap::Statistics::default()),
        };
        let align = start.elapsed().as_nanos();
        let matrices = if image.is_some() { &owned } else { &rows };
        let cells = matrices.iter().map(Vec::len).sum::<usize>();
        debug_assert!(image.is_none() || stats.cells == cells);
        let (answer, work) = contract::run(
            matrices,
            matches!(strategy, "split" | "either"),
            strategy == "either",
        );
        drop(owned);
        let end = start.elapsed().as_nanos();
        println!(
            concat!(
                "count\tstrategy={}\ttrial={}\tanswer={}\tmemberships={}\tterms={}\tproducts={}\tcells={}",
                "\tcuts={}\tremoved={}\tchain_visits={}\tmerge_steps={}\tresidual_terms={}",
                "\talign_ns={}\tcontract_drop_ns={}\ttotal_ns={}"
            ),
            strategy,
            trial,
            answer,
            stats.memberships,
            stats.terms,
            stats.products,
            cells,
            work.cuts,
            work.removed,
            work.chain_visits,
            work.merge_steps,
            work.residual_terms,
            align,
            end - align,
            end
        );
    }
    Ok(())
}

fn main() -> Result<()> {
    ensure(usize::BITS == 64, "requires a 64-bit host")?;
    let args: Vec<_> = env::args().skip(1).collect();
    let (limits, args) = Limits::parse(&args)?;
    match args {
        [cmd, mode, source, target] if cmd == "build" => {
            build(limits, mode, source, target, "plain")
        }
        [cmd, mode, source, target, codec] if cmd == "build" => {
            build(limits, mode, source, target, codec)
        }
        [cmd, img, order, target, prefix @ ..] if cmd == "scan" => {
            dump(limits, img, order, target, prefix)
        }
        [cmd, mode, source, p, q, r, n] if cmd == "count" => measure(
            limits,
            mode,
            source,
            [integer(p)?, integer(q)?, integer(r)?],
            integer(n)?,
        ),
        [cmd, img, p, q, r, cap, path] if cmd == "emit" => {
            let graph = open(img, limits)?;
            let query = [integer(p)?, integer(q)?, integer(r)?];
            let limit = integer(cap)?;
            let start = Instant::now();
            let n = publish::commit(path, |sink| {
                overlap::emit(&graph, query, limit, |row| {
                    for v in row {
                        sink.write_all(&v.to_le_bytes())?
                    }
                    Ok(())
                })
            })?;
            println!("emit\trows={n}\tns={}", start.elapsed().as_nanos());
            Ok(())
        }
        [cmd, img, shape, p, q, tail @ ..] if cmd == "pair" => {
            paircli::execute(limits, img, shape, [integer(p)?, integer(q)?], tail)
        }
        [cmd, img, p, q, r, tail @ ..] if cmd == "ring" => {
            ringcli::execute(limits, img, [integer(p)?, integer(q)?, integer(r)?], tail)
        }
        [cmd, path] if cmd == "check" => open(path, limits)?.check_grouping(),
        _ => Err(invalid(
            "expected build MODE SPO IMG, scan IMG ORDER OUT [PREFIX...], emit IMG P Q R LIMIT OUT, check IMG, or count STRATEGY INPUT P Q R CALLS",
        )),
    }
}
