//! Untimed private oracle reader. Return checksummed store pages in index
//! order, with no executor state, search logic or access to online decisions.
//! The pipe contains private IDs. Never include its contents in a receipt.
use std::error::Error;
use std::io::{self, BufRead, Write};
use triplelight::model::{Perm, TermId};
use triplelight::rdf::NamedNode;
use triplelight::storage::{Dictionary, DiskSnapshot, Snapshot, disk_index};

const PAGE: usize = 128;

fn serve(
    graph: &dyn Snapshot,
    predicate: TermId,
    mut requests: impl BufRead,
    mut replies: impl Write,
) -> Result<(), Box<dyn Error>> {
    let mut forward = graph.probe(Perm::Pso);
    let mut reverse = graph.probe(Perm::Pos);
    let mut line = String::new();
    loop {
        line.clear();
        if requests.read_line(&mut line)? == 0 {
            break;
        }
        let mut args = line.split_whitespace();
        let side = args.next().ok_or("expected direction")?;
        let id = TermId(args.next().ok_or("expected root")?.parse()?);
        if side == "a" {
            let active = graph.count(Perm::Spo, &[id])? > 0 || graph.count(Perm::Osp, &[id])? > 0;
            writeln!(replies, "{}", u8::from(active))?;
        } else {
            let probe = match side {
                "f" => &mut forward,
                "r" => &mut reverse,
                _ => return Err("unknown role".into()),
            };
            let prefix = [predicate, id];
            let mut next = TermId(args.next().ok_or("expected lower bound")?.parse()?);
            let degree = probe.count(&prefix)?;
            write!(replies, "{degree}")?;
            for _ in 0..PAGE.min(usize::try_from(degree)?) {
                let Some(found) = probe.seek(&prefix, next)? else {
                    break;
                };
                if found < next {
                    return Err("nonmonotone seek".into());
                }
                write!(replies, " {}", found.0)?;
                let Some(n) = found.0.checked_add(1) else {
                    break;
                };
                next = TermId(n);
            }
            writeln!(replies)?;
        }
        if args.next().is_some() {
            return Err("extra arguments".into());
        }
        replies.flush()?;
    }
    Ok(())
}

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = std::env::args().skip(1);
    let store = args.next().ok_or("missing store")?;
    let size = args.next().ok_or("missing triple count")?.parse::<u64>()?;
    if args.next().is_some() {
        return Err("use crj_prefix STORE TRIPLES".into());
    }
    disk_index::set_cache_budget_mb(256)?;
    let graph = DiskSnapshot::open(store)?;
    if graph.count(Perm::Spo, &[])? != size {
        return Err("wrong graph size".into());
    }
    let mut input = io::stdin().lock();
    let mut name = String::new();
    input.read_line(&mut name)?;
    let p = NamedNode::new(name.trim())?;
    let predicate = graph.lookup(&p.into())?.ok_or("predicate absent")?;
    serve(
        &graph,
        predicate,
        input,
        io::BufWriter::new(io::stdout().lock()),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::rdf::Triple;
    use triplelight::storage::MemorySnapshot;

    #[test]
    fn page_seek_reverse_and_domain() -> Result<(), Box<dyn Error>> {
        let node = |n: usize| NamedNode::new(format!("urn:test:{n}")).unwrap();
        let graph =
            MemorySnapshot::from_triples((2..=131).map(|i| Triple::new(node(0), node(1), node(i))));
        let term = |i| graph.lookup(&node(i).into()).unwrap().unwrap().0;
        let (s, p) = (term(0), term(1));
        let mut objects: Vec<_> = (2..=131).map(term).collect();
        objects.sort_unstable();
        let (first, tail) = (objects[0], objects[128]);
        let input =
            format!("f {s} 0\nf {s} {tail}\nr {first} 0\nf {first} 0\na {first}\na {s}\na {p}\n");
        let mut out = Vec::new();
        serve(&graph, TermId(p), input.as_bytes(), &mut out)?;
        let rows: Vec<Vec<u64>> = std::str::from_utf8(&out)?
            .lines()
            .map(|line| {
                line.split_whitespace()
                    .map(|x| x.parse().unwrap())
                    .collect()
            })
            .collect();
        assert_eq!(rows[0][0], 130);
        assert_eq!(rows[0][1..], objects[..128]);
        assert_eq!(rows[1], [130, objects[128], objects[129]]);
        assert_eq!(rows[2], [1, s]);
        assert_eq!(rows[3], [0]);
        assert_eq!(rows[4..], [vec![1], vec![1], vec![0]]);
        assert!(serve(&graph, TermId(p), &b"x 1 0\n"[..], Vec::new()).is_err());
        Ok(())
    }
}
