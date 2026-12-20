//! Read-only local oracle for corpus_memory_pack.py. Values on this private
//! pipe include physical IDs. Neither prompts nor replies are public evidence.
//! Restrict the probe to stored permutations, no scan or regroup operations.
use std::{
    error::Error,
    io::{self, BufRead, Read, Write},
};
use triplelight::{
    model::{Perm, TermId},
    rdf::Term,
    storage::{DiskSnapshot, Snapshot, disk_index},
};

const LIMIT: usize = 65_536;
const REQUEST: usize = 16_384;

fn probe(snapshot: &dyn Snapshot, input: &str) -> Result<Option<u64>, Box<dyn Error>> {
    if let Some(iri) = input.strip_prefix("iri ") {
        let term = iri.parse::<Term>().map_err(|_| "invalid IRI")?;
        if !matches!(term, Term::NamedNode(_)) {
            return Err("IRI required".into());
        }
        return Ok(snapshot.lookup(&term)?.map(|id| id.0));
    }
    let mut args = input.split_ascii_whitespace();
    let op = args.next().ok_or("missing operation")?;
    let order = match args.next() {
        Some("spo") => Perm::Spo,
        Some("osp") => Perm::Osp,
        Some("pso") => Perm::Pso,
        Some("pos") => Perm::Pos,
        _ => return Err("must use a stored order".into()),
    };
    let mut key = args
        .map(|n| n.parse::<u64>().map(TermId))
        .take(4)
        .collect::<Result<Vec<_>, _>>()?;
    match (op, key.len()) {
        ("count", 1..=3) => Ok(Some(snapshot.count(order, &key)?)),
        ("seek", 2..=3) => {
            let target = key.pop().unwrap();
            Ok(snapshot.seek(order, &key, target)?.map(|id| id.0))
        }
        _ => Err("invalid prefix or operation".into()),
    }
}

fn main() -> Result<(), Box<dyn Error>> {
    let store = std::env::args_os().nth(1).ok_or("store required")?;
    disk_index::set_cache_budget_mb(16)?;
    let snapshot = DiskSnapshot::open(store)?;
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    writeln!(output, "triples {}", snapshot.count(Perm::Spo, &[])?)?;
    output.flush()?;
    for _ in 0..LIMIT {
        let mut line = String::new();
        let n = input.by_ref().take(REQUEST as u64).read_line(&mut line)?;
        if n == 0 {
            return Ok(());
        }
        let result = probe(
            &snapshot,
            line.strip_suffix('\n').ok_or("long or truncated line")?,
        )?;
        match result {
            Some(value) => writeln!(output, "{value}")?,
            None => writeln!(output, "-")?,
        }
        output.flush()?;
    }
    Err("operation limit exhausted".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::storage::MemorySnapshot;

    #[test]
    fn probes_are_bounded_sorted_and_exact() {
        let db = MemorySnapshot::from_ntriples(
            &b"<urn:a> <urn:p> <urn:b> .\n<urn:c> <urn:p> <urn:b> .\n"[..],
        )
        .unwrap();
        let p = probe(&db, "iri <urn:p>").unwrap().unwrap();
        let b = probe(&db, "iri <urn:b>").unwrap().unwrap();
        assert_eq!(probe(&db, "iri <urn:absent>").unwrap(), None);
        assert_eq!(probe(&db, &format!("count pos {p} {b}")).unwrap(), Some(2));
        let first = probe(&db, &format!("seek pso {p} 0")).unwrap().unwrap();
        let second = probe(&db, &format!("seek pos {p} {b} {}", first + 1))
            .unwrap()
            .unwrap();
        assert!(first < second);
        assert_eq!(
            probe(&db, &format!("seek pso {p} {}", second + 1)).unwrap(),
            None
        );
        for invalid in [
            "seek sop 0 0",
            "seek ops 0 0",
            "count spo",
            "seek pso 1",
            "count spo 1 2 3 4",
            "seek pos 1 2 3 4",
            "iri _:v",
            "scan spo 0",
        ] {
            assert!(probe(&db, invalid).is_err());
        }
    }
}
