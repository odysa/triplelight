//! Measured search over one immutable image. Supply one demand per
//! invocation. This fixture builds only small images locally.
#[path = "../../contract.rs"]
pub mod contract;
#[path = "../mod.rs"]
pub mod radical;
use contract::{Index, Work};
use radical::{
    reach::{
        ordered::{
            paired::{Policy, Product, Stats},
            Endpoint,
        },
        Failure,
    },
    CycleCheck, Relation, Routing, Shape, Validation,
};
use std::fs::{File, OpenOptions};
use std::io::{self, BufReader, BufWriter, Read, Write};

fn invalid(text: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, text)
}

fn build(rows: &str, path: &str) -> io::Result<()> {
    let source = File::open(rows)?;
    let size = source.metadata()?.len();
    if size % 24 != 0 || size > 24 * (1 << 20) {
        return Err(invalid("expected up to 2^20 SPO triples"));
    }
    let mut stream = BufReader::with_capacity(24 * 4096, source);
    let mut input = Vec::with_capacity((size / 24) as usize);
    for _ in 0..size / 24 {
        let mut bytes = [0; 24];
        stream.read_exact(&mut bytes)?;
        let row = [0, 8, 16].map(|i| u64::from_le_bytes(bytes[i..i + 8].try_into().unwrap()));
        if input.last().is_some_and(|r| *r > row) {
            return Err(invalid("decreasing SPO"));
        }
        if input.last() != Some(&row) {
            input.push(row);
        }
    }
    if stream.read(&mut [0])? != 0 {
        return Err(invalid("source grew"));
    }
    let db = Relation::routed(&input, Shape::Runs, Routing::Reverse);
    let mut sink = BufWriter::with_capacity(
        65536,
        OpenOptions::new().create_new(true).write(true).open(path)?,
    );
    db.write(&mut sink)?;
    sink.flush()?;
    println!(
        "built rows={} input={} bytes={}",
        input.len(),
        size,
        sink.get_ref().metadata()?.len()
    );
    Ok(())
}

fn open(path: &str) -> io::Result<Relation> {
    let file = File::open(path)?;
    let n = file.metadata()?.len();
    let mut input = BufReader::with_capacity(65536, file);
    let (db, receipt) =
        Relation::open_reader_with(&mut input, n, Validation::Ready, CycleCheck::Walk)?;
    let sample = receipt
        .samples
        .ok_or_else(|| invalid("expected reverse samples"))?;
    if sample.method != CycleCheck::Walk || receipt.method != Validation::Ready {
        return Err(invalid("unexpected verifier"));
    }
    let size = db.size();
    let [h, d, c] = db.incidence_dimensions();
    println!("open image={n} heads={h} labels={d} tokens={c} payload={} navigation={} framing={} replicas={} samples={} sample_bytes={} sample_space={} probes={} incidence={} check_space={}",size.payload,size.navigation,size.framing,size.replicas,sample.count,sample.packed_bytes,sample.workspace,receipt.owner_checks,receipt.incidence_bytes,receipt.workspace);
    #[cfg(feature = "footprint")]
    println!(
        "checks decode={} validate={}",
        receipt.decode_bytes, receipt.check_bytes
    );
    Ok(db)
}

// Arguments are comma-separated term,weight pairs. A dash denotes
// an empty side. Input order need not match the output order.
fn side(text: &str) -> io::Result<Vec<Endpoint>> {
    if text == "-" {
        return Ok(Vec::new());
    }
    let numbers = text
        .split(',')
        .map(|part| part.parse::<u64>().map_err(io::Error::other))
        .collect::<io::Result<Vec<_>>>()?;
    if numbers.len() % 2 != 0 {
        return Err(invalid("unpaired endpoint"));
    }
    Ok(numbers
        .chunks_exact(2)
        .map(|pair| (pair[0], pair[1]))
        .collect())
}

fn work(w: &Work) {
    println!(
        "work reads={} decoded={} sorted={} buffered={}",
        w.read_bytes, w.decoded, w.sorted, w.buffered
    );
}

fn summary(n: u128, stats: &Stats, w: &Work) {
    work(w);
    println!("result total={n} reserved={} rectangles={} prior={} fresh={} improved={} reused={} predicate={}",stats.reserved,stats.rectangles,stats.contacts[0],stats.contacts[1],stats.improved,stats.reused,stats.setup_bytes[0]);
    println!(
        "meter service={} sliced={}",
        stats.service,
        u8::from(stats.sliced)
    );
    if let Some(a) = stats.paging {
        println!("paging fixed={} allocations={} requested={} superseded={} margin={} pages={} page_bytes={} populated={} inputs={} output={}", a.fixed,a.allocations,a.requested,a.superseded,a.margin,a.pages,a.page_bytes,a.populated,a.inputs,a.output);
    }
    if let Some(r) = &stats.retired {
        println!(
            "retire backward={} longest={} cleared={} links={} roots={} probes={}",
            u8::from(r.backward),
            r.longest,
            r.cleared,
            r.links,
            r.roots,
            r.probes
        );
    }
    if stats.funded {
        println!(
            "funding left={} right={}",
            stats.pending[0], stats.pending[1]
        );
    }
    for (i, key) in ["left", "right"].into_iter().enumerate() {
        println!(
            "{key}_units count={} completed={} largest={} allowance={} residual={}",
            stats.units[i],
            stats.completed[i],
            stats.maximum[i],
            stats.allowance[i],
            stats.residual[i]
        );
        let o = &stats.explored[i];
        println!("{key} distinct={} classes={} seeded={} expanded={} reached={} probes={} transitions={} jumps={} signatures={} expansion={}",stats.distinct[i],stats.classes[i],stats.seeded[i],stats.expanded[i],stats.reached[i],o.probes,o.transitions,o.jumps,stats.setup_bytes[i+1],stats.expansion_bytes[i]);
    }
}

fn paths(p: &Product) -> io::Result<()> {
    for (key, occurrences) in [("source", p.sources()), ("target", p.targets())] {
        for (id, weight) in occurrences {
            println!("{key} {id} {weight}");
        }
    }
    for hit in p.witnesses() {
        let (left, right) = hit.rectangle();
        let [f, r] = hit.sides();
        println!(
            "rectangle {} {} {} {} {f} {r}",
            left.start, left.end, right.start, right.end
        );
    }
    let mut chain = Vec::with_capacity(p.stats().paging.map_or(0, |a| a.output / 8));
    let mut emitted = 0;
    let mut interior = 0;
    let mut swaps = 0;
    for (i, j, w) in p.pairs() {
        chain.clear();
        if !w.path(i, j, &mut chain) || chain.len() != w.edges() + 1 {
            return Err(invalid("malformed reconstructed path"));
        }
        print!("path {i} {j}");
        for id in &chain {
            print!(" {id}");
        }
        println!();
        emitted += chain.len();
        interior += chain.len() - 2;
        swaps += w.sides()[0] / 2;
    }
    println!(
        "proof vectors={} ids={emitted} steps={interior} swaps={swaps} buffer={}",
        p.storage(),
        8 * chain.capacity()
    );
    Ok(())
}

fn refuse(error: Failure, w: &Work) {
    work(w);
    match error {
        Failure::Budget { bound, limit } => println!("refusal bound={bound} limit={limit}"),
        Failure::Overflow => println!("refusal overflow=1"),
    }
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    if let [task, rows, path] = args.as_slice() {
        if task == "build" {
            return build(rows, path);
        }
    }
    let [kind, schedule, path, cap, p, l, r] = args.as_slice() else {
        return Err(invalid(
            "build SPO IMAGE | total|product|cache [page-|serial-]forward|reverse|paired|credit|sliced|funded IMAGE LIMIT P LEFT RIGHT",
        ));
    };
    let paged = schedule.strip_prefix("page-");
    let serial = schedule.strip_prefix("serial-");
    let policy = match paged.or(serial).unwrap_or(schedule) {
        "forward" => Policy::Forward,
        "reverse" => Policy::Reverse,
        "paired" => Policy::Paired,
        "credit" => Policy::Credit,
        "sliced" => Policy::Sliced,
        "funded" => Policy::Funded,
        _ => return Err(invalid("unknown schedule")),
    };
    let plan = if serial.is_some() {
        policy
            .serial()
            .ok_or_else(|| invalid("one-sided policy required"))?
    } else {
        policy.plan(paged.is_some())
    };
    let (cap, p) = (
        cap.parse().map_err(io::Error::other)?,
        p.parse().map_err(io::Error::other)?,
    );
    let (left, right) = (side(l)?, side(r)?);
    let db = open(path)?;
    let mut w = Work::default();
    match kind.as_str() {
        "total" => match plan.total(&db, p, &left, &right, cap, &mut w) {
            Ok((n, stats)) => summary(n, &stats, &w),
            Err(error) => refuse(error, &w),
        },
        "product" => match plan.product(&db, p, &left, &right, cap, &mut w) {
            Ok(product) => {
                summary(product.count(), product.stats(), &w);
                paths(&product)?;
            }
            Err(error) => refuse(error, &w),
        },
        #[cfg(feature = "footprint")]
        "cache" => {
            let (value, paid, [lines, _, _, _]) =
                db.cache_model(|work| plan.total(&db, p, &left, &right, cap, work));
            println!(
                "cache refs={} lines={} small={} large={}",
                lines.references, lines.sequential_lines, lines.misses_32k, lines.misses_2m
            );
            match value {
                Ok((n, stats)) => summary(n, &stats, &paid),
                Err(error) => refuse(error, &paid),
            }
        }
        _ => return Err(invalid("unknown mode")),
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bags_accept_extremes_and_reject_invalid_pairs() {
        assert!(side("-").unwrap().is_empty());
        assert!(side("1,1,1").is_err());
        assert!(side("1,-1").is_err());
        let text = format!("0,{},0,0,{},2", u64::MAX, u64::MAX);
        assert_eq!(side(&text).unwrap(), [(0, u64::MAX), (0, 0), (u64::MAX, 2)]);
    }
}
