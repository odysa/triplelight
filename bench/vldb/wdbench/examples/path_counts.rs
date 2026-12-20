//! Offline checks on a frozen, read-only WDBench graph. The independent
//! HDT program verifies the two query shapes. No query plans are invoked
//! here. Input order is STORE CACHE_MIB LEFT RIGHT EXTRA TYPE ANCESTOR.
use std::{
    collections::{BTreeSet, HashMap},
    error::Error,
    io,
};
use triplelight::{
    model::{Perm, TermId, TripleBatch, id_tag},
    rdf::NamedNode,
    storage::{Dictionary, DiskSnapshot, Snapshot, disk_index},
};

/// Merge leading keys without retaining either entire domain.
struct Keys<'a> {
    batches: Box<dyn Iterator<Item = io::Result<TripleBatch>> + 'a>,
    keys: std::vec::IntoIter<TermId>,
    previous: Option<TermId>,
}

impl<'a> Keys<'a> {
    fn open(graph: &'a dyn Snapshot, perm: Perm) -> Self {
        Self {
            batches: graph.scan(perm, &[]),
            keys: Vec::new().into_iter(),
            previous: None,
        }
    }

    fn next(&mut self) -> io::Result<Option<TermId>> {
        loop {
            if let Some(id) = self.keys.next() {
                if self.previous == Some(id) {
                    continue;
                }
                assert!(self.previous < Some(id));
                self.previous = Some(id);
                return Ok(Some(id));
            }
            let Some(batch) = self.batches.next() else {
                return Ok(None);
            };
            let [mut first, _, _] = batch?.cols;
            first.dedup();
            self.keys = first.into_iter();
        }
    }
}

#[derive(Default, Debug, Eq, PartialEq)]
struct Domain {
    subjects: u64,
    objects: u64,
    shared: u64,
    blanks: u64,
    literals: u64,
}

fn domain(graph: &dyn Snapshot) -> io::Result<Domain> {
    let mut subjects = Keys::open(graph, Perm::Spo);
    let mut objects = Keys::open(graph, Perm::Osp);
    let (mut s, mut o) = (subjects.next()?, objects.next()?);
    let mut d = Domain::default();
    while let Some(x) = match (s, o) {
        (Some(a), Some(b)) => Some(a.min(b)),
        _ => s.or(o),
    } {
        d.shared += u64::from(s == o);
        d.blanks += u64::from(id_tag::of(x) == id_tag::BLANK_NODE);
        d.literals += u64::from(matches!(id_tag::of(x), id_tag::LITERAL | id_tag::INLINE));
        if s == Some(x) {
            d.subjects += 1;
            s = subjects.next()?;
        }
        if o == Some(x) {
            d.objects += 1;
            o = objects.next()?;
        }
    }
    Ok(d)
}

fn rows(
    graph: &dyn Snapshot,
    order: Perm,
    predicate: TermId,
    mut visit: impl FnMut(TermId, &[TermId]),
) -> io::Result<()> {
    let mut key = None;
    let mut row = Vec::new();
    for batch in graph.scan(order, &[predicate]) {
        let [_, keys, terms] = batch?.cols;
        for (x, y) in keys.into_iter().zip(terms) {
            if key != Some(x) {
                if let Some(last) = key {
                    assert!(last < x);
                    visit(last, &row);
                    row.clear();
                }
                key = Some(x);
            }
            assert!(row.last().is_none_or(|last| *last < y));
            row.push(y);
        }
    }
    if let Some(last) = key {
        visit(last, &row)
    }
    Ok(())
}

#[derive(Default)]
struct Adjacency {
    starts: Vec<(TermId, usize)>,
    targets: Vec<TermId>,
}

impl Adjacency {
    fn read(graph: &dyn Snapshot, order: Perm, predicate: TermId) -> io::Result<Self> {
        let mut result = Self::default();
        rows(graph, order, predicate, |x, row| {
            result.starts.push((x, result.targets.len()));
            result.targets.extend_from_slice(row);
        })?;
        Ok(result)
    }

    fn step(&self, x: TermId) -> &[TermId] {
        let Ok(i) = self.starts.binary_search_by_key(&x, |&(key, _)| key) else {
            return &[];
        };
        let end = self.starts.get(i + 1).map_or(self.targets.len(), |v| v.1);
        &self.targets[self.starts[i].1..end]
    }

    fn closure(&self, start: TermId) -> Vec<TermId> {
        let mut stack = vec![start];
        let mut seen = BTreeSet::from([start]);
        while let Some(x) = stack.pop() {
            for &y in self.step(x) {
                if seen.insert(y) {
                    stack.push(y)
                }
            }
        }
        seen.into_iter().collect()
    }
}

fn overlap(mut a: &[TermId], mut b: &[TermId]) -> u64 {
    let mut n = 0;
    while let ([x, xs @ ..], [y, ys @ ..]) = (a, b) {
        if x == y {
            n += 1
        }
        if x <= y {
            a = xs
        }
        if x >= y {
            b = ys
        }
    }
    n
}

/// Intersect forward and reverse closures. Remove their one common root
/// because the domain pass already counted every identity witness.
fn nonidentities(graph: &dyn Snapshot, left: TermId, right: TermId) -> io::Result<u64> {
    let left = Adjacency::read(graph, Perm::Pso, left)?;
    let right = Adjacency::read(graph, Perm::Pos, right)?;
    let mut total = 0u64;
    for &(x, _) in &left.starts {
        if right.step(x).is_empty() {
            continue;
        }
        let n = overlap(&left.closure(x), &right.closure(x));
        total = total.checked_add(n.checked_sub(1).unwrap()).unwrap();
    }
    Ok(total)
}

#[derive(Default, Debug, Eq, PartialEq)]
struct Product {
    subjects: u64,
    direct: u128,
    total: u128,
}

/// For each ordered pair of independent private roots count distinct
/// common targets. Compute the two off-diagonal orientations together.
fn repeated(graph: &dyn Snapshot, extra: TermId, kind: TermId, sup: TermId) -> io::Result<Product> {
    let ancestor = Adjacency::read(graph, Perm::Pso, sup)?;
    let mut degree = Vec::new();
    rows(graph, Perm::Pso, extra, |s, row| {
        degree.push((s, row.len()))
    })?;
    let mut next = degree.into_iter().peekable();
    let mut cache = HashMap::new();
    let mut retained = 0usize;
    let mut product = Product::default();
    rows(graph, Perm::Pso, kind, |x, types| {
        while next.peek().is_some_and(|&(s, _)| s < x) {
            next.next();
        }
        let Some((_, m)) = next.next_if(|&(s, _)| s == x) else {
            return;
        };
        if retained > 2_000_000 || cache.len() >= 65_536 {
            cache.clear();
            retained = 0;
        }
        for &root in types {
            cache.entry(root).or_insert_with(|| {
                let reached = ancestor.closure(root);
                retained += reached.len();
                reached
            });
        }
        let c = types.len() as u128;
        let weight = m as u128 * c;
        let mut score = 0u128;
        for (i, root) in types.iter().enumerate() {
            let reached = &cache[root];
            score += reached.len() as u128;
            for other in &types[..i] {
                score += 2 * u128::from(overlap(reached, &cache[other]));
            }
        }
        product.subjects += 1;
        product.direct = product
            .direct
            .checked_add(weight.checked_mul(c).unwrap())
            .unwrap();
        product.total = product
            .total
            .checked_add(weight.checked_mul(score).unwrap())
            .unwrap();
    })?;
    Ok(product)
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let [store, cache, l, r, m, t, a] = args.as_slice() else {
        return Err("expected STORE CACHE_MIB LEFT RIGHT EXTRA TYPE ANCESTOR".into());
    };
    disk_index::set_cache_budget_mb(cache.parse()?)?;
    let graph = DiskSnapshot::open(store)?;
    let predicate = |iri: &str| -> Result<_, Box<dyn Error>> {
        graph
            .lookup(&NamedNode::new(iri)?.into())?
            .ok_or_else(|| "missing predicate".into())
    };
    let triples = graph.count(Perm::Spo, &[])?;
    println!("triples {triples}");
    let n = nonidentities(&graph, predicate(l)?, predicate(r)?)?;
    println!("nonidentity {n}");
    let p = repeated(&graph, predicate(m)?, predicate(t)?, predicate(a)?)?;
    println!(
        "joint_subjects {}\ndirect_bound {}\nfan_total {}",
        p.subjects, p.direct, p.total
    );
    let d = domain(&graph)?;
    println!(
        "subjects {}\nobjects {}\nshared {}",
        d.subjects, d.objects, d.shared
    );
    println!(
        "blanks {}\nliterals {}\ndomain {}",
        d.blanks,
        d.literals,
        d.subjects + d.objects - d.shared
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use triplelight::{
        exec::{QueryResult, query},
        storage::MemorySnapshot,
    };

    fn size(graph: &MemorySnapshot, body: &str) -> usize {
        let q = format!("PREFIX : <urn:> SELECT * WHERE {{ {body} }}");
        let QueryResult::Solutions { rows, .. } = query(graph, &q).unwrap() else {
            panic!("SELECT")
        };
        rows.len()
    }

    #[test]
    fn role_identity_and_private_slot_products_match_unrestricted_selects() {
        let graph = MemorySnapshot::from_ntriples(
            br#"
            _:x <urn:left> <urn:y> .
            _:x <urn:left> _:x .
            <urn:y> <urn:right> _:x .
            _:x <urn:extra> "v" .
            _:x <urn:extra> "w" .
            _:x <urn:type> _:a .
            _:x <urn:type> <urn:b> .
            _:a <urn:sup> <urn:z> .
            <urn:b> <urn:sup> <urn:z> .
            <urn:z> <urn:sup> <urn:z> .
            <urn:q> <urn:unrelated> "literal" .
        "#
            .as_slice(),
        )
        .unwrap();
        let id = |s: &str| {
            graph
                .lookup(&NamedNode::new(format!("urn:{s}")).unwrap().into())
                .unwrap()
                .unwrap()
        };
        assert_eq!(
            domain(&graph).unwrap(),
            Domain {
                subjects: 6,
                objects: 8,
                shared: 5,
                blanks: 2,
                literals: 3,
            }
        );
        assert_eq!(nonidentities(&graph, id("left"), id("right")).unwrap(), 1);
        assert_eq!(size(&graph, "?x :left*/:right* ?x"), 10);
        assert_eq!(
            repeated(&graph, id("extra"), id("type"), id("sup")).unwrap(),
            Product {
                subjects: 1,
                direct: 8,
                total: 24
            }
        );
        assert_eq!(
            size(
                &graph,
                "?x :extra ?a . ?x :type ?b . ?x :type/:sup* ?z . ?x :type/:sup* ?z"
            ),
            24
        );
    }
}
