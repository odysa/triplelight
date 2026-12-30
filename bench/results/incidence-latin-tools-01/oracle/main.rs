//! Read-only independent V5 page reference. No query engine or planner.
use std::collections::BTreeSet;
use std::io::{self, BufWriter, Read, Result, Write};
use std::path::PathBuf;

mod ranks;
use ranks::{Case, EDGES, Hit, IDS, Links, ORIENT, Relation, TOTAL, bad, require};

#[cfg(not(test))]
use {
    sha2::{Digest, Sha256},
    triplelight_core::model::{Perm, TermId, id_tag},
    triplelight_rdf::{NamedNode, Term},
    triplelight_storage::{Dictionary, DiskSnapshot, Snapshot, disk_index},
};
#[cfg(test)]
mod tests;
#[cfg(test)]
use tests::*;

const GRAPH: u64 = 1_253_567_798;
const CACHE: usize = 64;
const IRI: [&str; 2] = [
    "http://www.wikidata.org/prop/direct/P106",
    "http://www.wikidata.org/prop/direct/P279",
];

fn predicate(db: &DiskSnapshot, key: &str) -> Result<TermId> {
    let term = Term::NamedNode(NamedNode::new(key).map_err(|_| bad("invalid predicate IRI"))?);
    let id = db.lookup(&term)?.ok_or_else(|| bad("predicate absent"))?;
    require(
        id_tag::of(id) == id_tag::IRI && db.resolve(id)? == term,
        "predicate dictionary inconsistency",
    )?;
    Ok(id)
}

struct Stream {
    digest: String,
    non_iri: usize,
}

fn read(db: &DiskSnapshot, p: TermId, order: Perm, r: &mut Relation) -> Result<Stream> {
    let mut hash = Sha256::new();
    let mut non_iri = 0;
    for batch in db.scan(order, &[p]) {
        let batch = batch?;
        let n = batch.len();
        require(
            n > 0 && batch.cols.iter().all(|c| c.len() == n),
            "empty or ragged batch",
        )?;
        for i in 0..n {
            let [k, a, b] = batch.cols.each_ref().map(|col| col[i]);
            require(k == p, "wrong predicate")?;
            if id_tag::of(a) != id_tag::IRI || id_tag::of(b) != id_tag::IRI {
                non_iri += 1
            }
            match order {
                Perm::Pos => r.pos(a.0, b.0)?,
                Perm::Pso => r.pso(a.0, b.0)?,
                _ => return Err(bad("only POS and PSO are authorized")),
            }
            for key in [k, a, b] {
                hash.update(key.0.to_le_bytes())
            }
        }
    }
    Ok(Stream {
        digest: hash.finalize().iter().map(|b| format!("{b:02x}")).collect(),
        non_iri,
    })
}

fn load(db: &DiskSnapshot, p: TermId, expected: usize, out: &mut impl Write) -> Result<Relation> {
    for order in [Perm::Pso, Perm::Pos] {
        require(
            db.count(order, &[])? == GRAPH && db.count(order, &[p])? == expected as u64,
            "wrong graph or predicate count",
        )?;
    }
    let mut r = Relation::new(expected)?;
    let pos = read(db, p, Perm::Pos, &mut r)?;
    let pso = read(db, p, Perm::Pso, &mut r)?;
    r.complete()?;
    require(pos.non_iri == pso.non_iri, "term tags differ")?;
    writeln!(
        out,
        "A\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
        p.0,
        r.rows(),
        r.groups(),
        r.max_degree(),
        r.bytes(),
        pso.non_iri,
        pso.digest,
        pos.digest
    )?;
    Ok(r)
}

fn verify(
    db: &DiskSnapshot,
    p: [TermId; 2],
    cases: &[Case],
    hits: &[Hit],
    out: &mut impl Write,
) -> Result<()> {
    let mut terms = BTreeSet::from(p);
    let mut addresses = BTreeSet::new();
    let mut degrees = BTreeSet::new();
    for h in hits {
        let q = cases[h.case].q;
        let [a, c, b] = h.projected.map(TermId);
        terms.extend([a, c, b]);
        addresses.extend([(p[0], a, c), (p[q], b, c)]);
        degrees.insert((p[if h.first == 0 { q } else { 0 }], c, h.degree));
    }
    for &(k, s, o) in &addresses {
        require(
            db.count(Perm::Pso, &[k, s, o])? == 1 && db.count(Perm::Pos, &[k, o, s])? == 1,
            "emitted edge missing at exact address",
        )?;
    }
    for &(k, c, n) in &degrees {
        require(
            db.count(Perm::Pos, &[k, c])? == u64::from(n),
            "degree witness disagrees",
        )?;
    }
    let mut previous = String::new();
    for &id in &terms {
        let term = db.resolve(id)?;
        let Term::NamedNode(iri) = &term else {
            return Err(bad("projected non-IRI term"));
        };
        let value = iri.as_str();
        require(
            id_tag::of(id) == id_tag::IRI && db.lookup(&term)? == Some(id),
            "dictionary round trip",
        )?;
        let canonical = term.to_string();
        require(
            value.len() <= 4096
                && !value.chars().any(char::is_control)
                && canonical == format!("<{value}>")
                && previous < canonical,
            "noncanonical or unsorted IRI",
        )?;
        previous = canonical;
        writeln!(out, "T\t{}\t{value}", id.0)?;
    }
    writeln!(
        out,
        "V\t{}\t{}\t{}",
        terms.len(),
        addresses.len(),
        degrees.len()
    )
}

fn solve(
    db: &DiskSnapshot,
    mut cases: Vec<Case>,
    expand: bool,
    out: &mut impl Write,
) -> Result<()> {
    require(db.iri_ids_in_text_order(), "unified dictionary required")?;
    let p = [predicate(db, IRI[0])?, predicate(db, IRI[1])?];
    require(p[0] < p[1], "predicate IDs must be distinct and ordered")?;
    writeln!(out, "B\t1\t{GRAPH}\t{}\t{}\t{CACHE}", p[0].0, p[1].0)?;
    let rel = [
        load(db, p[0], EDGES[0], out)?,
        load(db, p[1], EDGES[1], out)?,
    ];
    let links = Links::build(&rel)?;
    require(links.totals == TOTAL, "HDT cardinality disagreement")?;
    writeln!(
        out,
        "J\t{}\t{}\t{}\t{}",
        links.totals[0],
        links.totals[1],
        links.shared,
        links.bytes()
    )?;
    for (q, first) in ORIENT {
        match links.path(&rel, q, first).wrap()? {
            Some(c) => {
                writeln!(out, "W\t{}\t{}\t{}", IDS[q], first, c.offset)?;
                if expand && !cases.contains(&c) {
                    cases.push(c)
                }
            }
            None if expand => return Err(bad("required deep boundary absent")),
            None => writeln!(out, "W\t{}\t{}\t-", IDS[q], first)?,
        }
    }
    for (i, c) in cases.iter().enumerate() {
        writeln!(out, "C\t{}\t{}\t{}\t{}", i, IDS[c.q], c.offset, c.limit)?;
    }
    let mut hits = Vec::new();
    for (q, first) in ORIENT {
        links.path(&rel, q, first).sample(&cases, &mut hits)?;
    }
    hits.sort_unstable_by_key(|h| (h.case, h.first, h.row));
    let arrays = rel.iter().map(Relation::bytes).sum::<usize>() + links.bytes();
    drop((rel, links));
    verify(db, p, &cases, &hits, out)?;
    for h in &hits {
        let [a, c, b] = h.projected;
        writeln!(
            out,
            "R\t{}\t{}\t{}\t{a}\t{c}\t{b}\t{}\t{}\t{}\t{}",
            h.case, h.first, h.row, h.outer_ordinal, h.inner_begin, h.degree, h.local
        )?;
    }
    writeln!(
        out,
        "Z\t{}\t{}\t{}\t{}",
        cases.len(),
        hits.len(),
        arrays,
        hits.capacity() * size_of::<Hit>()
    )
}

fn main() -> Result<()> {
    let mut args = std::env::args_os().skip(1);
    let path = PathBuf::from(args.next().ok_or_else(|| bad("expected snapshot path"))?);
    let expand = match args.next().as_deref() {
        None => false,
        Some(s) if s == "--wraps" => true,
        _ => return Err(bad("unknown argument")),
    };
    require(args.next().is_none(), "excess arguments")?;
    let mut raw = String::new();
    io::stdin().take(8193).read_to_string(&mut raw)?;
    let cases = raw.lines().map(Case::parse).collect::<Result<Vec<_>>>()?;
    require(
        raw.len() <= 8192 && (1..=64).contains(&cases.len()),
        "request limits",
    )?;
    disk_index::set_cache_budget_mb(CACHE)?;
    let db = DiskSnapshot::open(path)?;
    let mut out = BufWriter::new(io::stdout().lock());
    solve(&db, cases, expand, &mut out)?;
    out.flush()
}
