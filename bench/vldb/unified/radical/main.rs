//! Standalone, opt-in subject grammar experiment. Input rows are three
//! little-endian u64 IDs, in nondecreasing SPO order. No dictionary.
#[path = "../contract.rs"]
mod contract;
#[path = "mod.rs"]
pub mod radical;
mod selection;

use contract::{Index, Triple, Work, ORDERS};
use radical::Relation;
use std::fs::File;
use std::io::{self, BufReader, BufWriter, Read, Write};

fn load(input: &str) -> io::Result<Vec<Triple>> {
    let f = File::open(input)?;
    let len = usize::try_from(f.metadata()?.len()).map_err(io::Error::other)?;
    if len % 24 != 0 {
        return Err(io::Error::other("truncated row"));
    }
    let mut source = BufReader::new(f);
    let mut rows = Vec::with_capacity(len / 24);
    for _ in 0..len / 24 {
        let mut row = [0; 3];
        for field in &mut row {
            let mut b = [0; 8];
            source.read_exact(&mut b)?;
            *field = u64::from_le_bytes(b);
        }
        if rows.last().is_some_and(|prev| *prev > row) {
            return Err(io::Error::other("unordered source"));
        }
        rows.push(row);
    }
    Ok(rows)
}

fn verify(mut rows: Vec<Triple>, db: &Relation) {
    rows.dedup();
    let mut work = Work::default();
    for order in ORDERS {
        rows.sort_unstable_by_key(|r| order.map(|i| r[i]));
        let mut expected = rows.iter();
        db.visit(order, &[], 0, None, &mut work, &mut |row| {
            assert_eq!(expected.next(), Some(&row));
            true
        });
        assert!(expected.next().is_none());
        assert_eq!(db.seek(order, &[], 0, &mut work), rows.first().copied());
        if let Some(&row) = rows.first() {
            let key = [row[order[0]], row[order[1]]];
            let n = rows.partition_point(|r| [r[order[0]], r[order[1]]] == key);
            let query = (order, key);
            let mut matched = 0;
            db.intersect(query, query, &mut work, &mut |id| {
                assert_eq!(id, rows[matched][order[2]]);
                matched += 1;
                true
            });
            assert_eq!(matched, n);
            assert_eq!(db.intersect_count(query, query, &mut work), n as u64);
        }
    }
    println!("verified={} {work:?}", rows.len());
}

fn main() -> io::Result<()> {
    let args = std::env::args().skip(1).collect::<Vec<_>>();
    match args.as_slice() {
        [task, input, path] if task == "verify" => {
            let db = Relation::open(&std::fs::read(path)?)?;
            verify(load(input)?, &db);
        }
        [task,path,p,l,r] if task=="proof" || task=="shared" => {
            let db=Relation::open(&std::fs::read(path)?)?;
            let mut w=Work::default();
            let p=p.parse::<u64>().map_err(io::Error::other)?;
            let advance=if task=="shared" {radical::reach::ordered::Advance::Shared} else {radical::reach::ordered::Advance::Certified};
            let proof=advance.solve(&db,p,&weighted(l)?,&weighted(r)?,radical::reach::DEFAULT_BUDGET,&mut w)
                .map_err(|e|io::Error::other(format!("{e:?}")))?;
            println!("count={} {:?} {w:?}",proof.count(),proof.metrics());
            println!("sources={:?} targets={:?}",proof.sources(),proof.targets());
            let mut path=Vec::new();
            for witness in proof.witnesses(){
                let (a,b)=witness.rectangle();
                path.clear();
                assert!(witness.path(a.start,b.start,&mut path));
                println!("left={a:?} right={b:?} head={} example={path:?}",witness.terminal_head());
            }
        }
        [task,path,p,l,r] if task=="reach" => {
            let db=Relation::open(&std::fs::read(path)?)?;
            let mut w=Work::default();
            let p=p.parse::<u64>().map_err(io::Error::other)?;
            let results=db.reach_bounded(p,&weighted(l)?,&weighted(r)?,radical::reach::DEFAULT_BUDGET,&mut w)
                .map_err(|e|io::Error::other(format!("{e:?}")))?;
            println!("count={} {results:?} {w:?}",results.count);
        }
        [task, path, rest @ ..] if task == "count" => {
            let db = Relation::open(&std::fs::read(path)?)?;
            let keys = rest
                .iter()
                .map(|x| x.parse::<u64>().map_err(io::Error::other))
                .collect::<io::Result<Vec<_>>>()?;
            let mut w = Work::default();
            let result = db
                .witness_count(&keys, &mut w)
                .ok_or_else(|| io::Error::other("no predicates or overflow"))?;
            println!("count={result} {w:?}");
        }
        [task, input, path] => {
            let rows = load(input)?;
            let db = if task=="build" {
                Relation::build(&rows)
            } else {
                let build = selection::parse(task).ok_or_else(|| io::Error::other("unknown layout"))?;
                build(&rows)
            };
            let mut out = BufWriter::new(File::create_new(path)?);
            db.write(&mut out)?;
            out.flush()?;
            println!(
                "{} metered={} rows={} size={:?}",
                Relation::NAME,
                Relation::METERED,
                db.count(ORDERS[0], &[], &mut Work::default()),
                db.size()
            );
        }
        _ => {
            return Err(io::Error::other(
                "(build|flat|local|runs|stride|stride:D|splice|splice:D|classes|vertical|horizontal|best|minimum)[-forward|-reverse|-grid][-search|-rank] SPO.bin IMAGE | verify SPO.bin IMAGE | count IMAGE P... | (reach|proof|shared) IMAGE P LEFT.tsv RIGHT.tsv",
            ))
        }
    }
    Ok(())
}

fn weighted(input: &str) -> io::Result<Vec<(u64, u64)>> {
    std::fs::read_to_string(input)?
        .lines()
        .map(|line| {
            let mut fields = line.split_ascii_whitespace();
            let parse = |value: Option<&str>| {
                value
                    .ok_or_else(|| io::Error::other("expected ID and weight"))?
                    .parse::<u64>()
                    .map_err(io::Error::other)
            };
            let pair = (parse(fields.next())?, parse(fields.next())?);
            if fields.next().is_some() {
                return Err(io::Error::other("extra weight column"));
            }
            Ok(pair)
        })
        .collect()
}
