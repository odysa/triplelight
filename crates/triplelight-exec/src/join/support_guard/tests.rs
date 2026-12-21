use super::{Pattern, Star, TermSlot, frontier::Queue};
use crate::sparql::{NamedNodePattern, PropertyPathExpression as Path, Query, TriplePattern};
use crate::{ComponentOutcome as Stop, MemoryBudget, TermId};
use sha2::{Digest, Sha256};
use triplelight_rdf::{BlankNode, NamedNode, Variable};

fn atom(a: &TermSlot, b: &TermSlot) -> TriplePattern {
    TriplePattern {
        subject: a.clone(),
        predicate: NamedNodePattern::NamedNode(NamedNode::new_unchecked("urn:p")),
        object: b.clone(),
    }
}

/// Enumerate every placement of a center, three other variables,
/// a fixed endpoint and an illegal blank in two or three ordinary
/// triples. Independent criterion on integer labels, before lowering.
#[test]
fn every_small_dependency_graph() {
    let vars = ["center", "a", "b", "c"].map(Variable::new_unchecked);
    let connector = TermSlot::BlankNode(BlankNode::new_unchecked("mid"));
    let term = |i: usize| match i {
        0..=3 => TermSlot::Variable(vars[i].clone()),
        4 => TermSlot::NamedNode(NamedNode::new_unchecked("urn:other")),
        _ => TermSlot::BlankNode(BlankNode::new_unchecked("extra")),
    };
    for n in [2usize, 3] {
        let sequence = n == 2;
        for code in 0..6usize.pow((2 * n) as u32) {
            let labels: Vec<_> = (0..2 * n)
                .map(|i| code / 6usize.pow(i as u32) % 6)
                .collect();
            let mut active = 0;
            let mut independent = 0;
            let mut valid = !labels.contains(&5);
            let mut patterns = Vec::new();
            for ab in labels.as_chunks::<2>().0 {
                let (a, b) = (ab[0], ab[1]);
                patterns.push(atom(&term(a), &term(b)));
                if a == 0 || b == 0 {
                    active += 1;
                    let leaf = a + b;
                    valid &= leaf != 0
                        && (leaf == 4 || labels.iter().filter(|&&j| j == leaf).count() == 1);
                } else {
                    independent += 1;
                    valid &= a < 4 || b < 4;
                }
            }
            let accepted = valid && active != 0 && independent != 0;
            let start = if sequence {
                patterns.push(atom(&term(0), &connector));
                connector.clone()
            } else {
                term(0)
            };
            let variables = (0..4)
                .filter(|&i| i == 0 || labels.contains(&i))
                .map(|i| vars[i].clone())
                .collect();
            let root = Pattern::Project {
                variables,
                inner: Box::new(Pattern::Join {
                    left: Box::new(Pattern::Bgp { patterns }),
                    right: Box::new(Pattern::Path {
                        subject: start,
                        path: Path::ZeroOrMore(Box::new(Path::NamedNode(
                            NamedNode::new_unchecked("urn:q"),
                        ))),
                        object: term(4),
                    }),
                }),
            };
            assert_eq!(Star::admit(&root).is_some(), accepted, "{labels:?}");
        }
    }
}

#[test]
fn frontier_membership_survives_tiers_collisions_and_exact_limit() {
    for n in [1usize, 2, 8, 9, 10, 16, 17, 18, 95, 129] {
        let bytes = ((n - 1) * 24) as u64;
        let budget = MemoryBudget::new(bytes).with_component_guard(n, u64::MAX, false);
        let mut meter = budget.component_attempt().unwrap();
        meter.add_vertex().unwrap();
        let mut q = Queue::new(&budget, &|| {}, TermId(1));
        // The inverse of the multiplicative hash forces all bucket
        // starts to zero, including in later tiers.
        let id = |k: usize| TermId((k as u64).wrapping_mul(0xf1de_83e1_9937_733d));
        for k in 1..n {
            q.discover(id(k), &mut meter).unwrap();
        }
        assert_eq!(budget.used(), bytes);
        for k in 1..n {
            q.discover(id(k), &mut meter).unwrap();
            assert_eq!(q.pop(), Some(id(k)));
        }
        q.discover(TermId(1), &mut meter).unwrap();
        assert_eq!(q.discover(id(n), &mut meter), Err(Stop::VertexLimit));
        assert_eq!(q.pop(), None);
        drop(q);
        assert_eq!(budget.used(), 0);
        meter.finish(Stop::VertexLimit);
        let report = budget.component_report().unwrap();
        assert_eq!(report.vertices, n as u64);
        assert_eq!(report.frontier_bytes, bytes);
        assert!(report.probes >= (n as u64).saturating_sub(1).pow(2));
    }
}

#[test]
fn frontier_declines_short_space_and_work_without_a_partial_insert() {
    for (quota, work, expected) in [
        (23, 99, Stop::Workspace),
        (24, 0, Stop::WorkLimit),
        (24, 1, Stop::WorkLimit),
    ] {
        let b = MemoryBudget::new(quota)
            .with_accounting()
            .with_component_guard(2, work, false);
        let mut meter = b.component_attempt().unwrap();
        meter.add_vertex().unwrap();
        let mut q = Queue::new(&b, &|| {}, TermId(1));
        assert_eq!(q.discover(TermId(2), &mut meter), Err(expected));
        assert_eq!(q.pop(), None);
        meter.finish(expected);
        let r = b.component_report().unwrap();
        assert_eq!(r.vertices, 1);
        assert!(r.work <= work);
        assert_eq!(b.used(), 0);
        assert!(b.report().unwrap().peak_reserved_bytes <= quota);
    }
}

fn sha(text: &str) -> String {
    use std::fmt::Write;
    let mut result = String::with_capacity(64);
    for octet in Sha256::digest(text.as_bytes()) {
        write!(&mut result, "{octet:02x}").unwrap();
    }
    result
}

#[test]
fn a_transiently_clipped_tier_later_doubles_without_a_spike() {
    let budget = MemoryBudget::new(4096).with_component_guard(129, 1 << 20, false);
    let hold = budget.try_charge(4096 - 24).unwrap();
    let mut meter = budget.component_attempt().unwrap();
    meter.add_vertex().unwrap();
    let mut queue = Queue::new(&budget, &|| {}, TermId(1));
    queue.discover(TermId(2), &mut meter).unwrap();
    drop(hold);
    assert_eq!(budget.used(), 24);
    for v in 2u64..=128 {
        queue.discover(TermId(v + 1), &mut meter).unwrap();
        assert!(budget.used() <= 24 * (2 * v - 2));
    }
    drop(queue);
    assert_eq!(budget.used(), 0);
}

fn digest(values: &mut [String]) -> String {
    values.sort_unstable();
    let joined = format!("[{}]", values.join(","));
    sha(&joined)
}

/// Independent AST check against the prior lexical preregistration.
/// The entire input and the selected multiset are hashed. No raw
/// query text, identity, term or per-query measurement is printed.
#[test]
#[ignore = "syntax only, requires private WDBENCH checkout"]
fn registered_component_eligibility() {
    let root = std::path::PathBuf::from(std::env::var_os("WDBENCH").unwrap());
    let mut all = Vec::new();
    let mut selected = Vec::new();
    let mut leading = 0;
    for name in ["single_bgps", "multiple_bgps", "opts", "paths", "c2rpqs"] {
        let text =
            std::fs::read_to_string(root.join("Queries").join(format!("{name}.txt"))).unwrap();
        for line in text.lines() {
            let (_, body) = line.split_once(',').unwrap();
            let query = format!("SELECT * WHERE {{ {body} }}");
            let hash = format!("\"{}\"", sha(&query));
            all.push(hash.clone());
            let Ok(Query::Select {
                dataset: None,
                pattern,
                ..
            }) = crate::sparql::parse_query(&query, None)
            else {
                panic!("failed to parse a full-corpus SELECT")
            };
            if let Some(rule) = Star::admit(&pattern) {
                leading += usize::from(rule.leading.is_some());
                selected.push(hash);
            }
        }
    }
    let full = digest(&mut all);
    let admitted = digest(&mut selected);
    eprintln!(
        "component-ast {} {} {leading} {full} {admitted}",
        all.len(),
        selected.len()
    );
    assert_eq!(all.len(), 2658);
    assert_eq!(
        full,
        "e5e81a9a6b7e052da5051b43686696e93606566f17fae0d4e0d94528e9b6816d"
    );
    assert_eq!((selected.len(), leading), (20, 19));
    assert_eq!(
        admitted,
        "52ec15536a2b6ce9fa4acdb5b92dc10337628f334e2c765ab5f67702ecbc4532"
    );
    // Optional private hash roster for a separately scheduled run.
    if let Some(path) = std::env::var_os("WDBENCH_COMPONENT_KEYS") {
        use std::io::Write;
        let mut options = std::fs::OpenOptions::new();
        options.write(true).create_new(true);
        #[cfg(unix)]
        {
            use std::os::unix::fs::OpenOptionsExt;
            options.mode(0o600);
        }
        let mut out = options.open(path).expect("new private file");
        writeln!(out, "[{}]", selected.join(",")).unwrap();
    }
}
