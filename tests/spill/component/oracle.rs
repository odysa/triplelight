//! Exhaustive two-node reachability, independent of the runtime
//! traversal. Test every binary relation for q and for the leading p.
use super::{Answer, Stop, evaluate, guarded, query, report, store};
use triplelight::exec::MemoryBudget;
use triplelight::rdf::Term;

fn graph(q: usize, p: usize) -> String {
    let mut s = "<urn:side> <urn:pass> <urn:y0> .
<urn:side> <urn:pass> <urn:y1> .
<urn:away> <urn:q> <urn:away> .
<urn:away> <urn:p> <urn:away> .\n"
        .to_string();
    for i in 0..2 {
        s.push_str(&format!("<urn:x{i}> <urn:leaf> <urn:l{i}> .\n"));
        for j in 0..2 {
            for (name, mask) in [("q", q), ("p", p)] {
                if mask & (1 << (2 * i + j)) != 0 {
                    s.push_str(&format!("<urn:x{i}> <urn:{name}> <urn:x{j}> .\n"));
                }
            }
        }
    }
    for mask in 0..4 {
        s.push_str(&format!("<urn:set{mask}> <urn:mark> <urn:away> .\n"));
        for i in 0..2 {
            if mask & (1 << i) != 0 {
                s.push_str(&format!(
                    "<urn:x{i}> <urn:out> <urn:set{mask}> .
<urn:set{mask}> <urn:in> <urn:x{i}> .\n"
                ));
            }
        }
    }
    s
}

fn bag(answer: &Answer) -> Vec<[String; 3]> {
    let (vars, rows) = answer.as_ref().unwrap();
    let positions = ["x", "leaf", "z"].map(|name| vars.iter().position(|v| v == name).unwrap());
    let mut result: Vec<_> = rows
        .iter()
        .map(|row| {
            positions.map(|j| {
                let Some(Term::NamedNode(v)) = &row[j] else {
                    panic!("expected bound IRI")
                };
                v.as_str().to_string()
            })
        })
        .collect();
    result.sort_unstable();
    result
}

fn expected(q: usize, p: usize, mask: usize, sequence: bool) -> Vec<[String; 3]> {
    let mut result = Vec::new();
    for i in 0..2 {
        for j in 0..2 {
            let first = if sequence {
                p & (1 << (2 * i + j)) != 0
            } else {
                i == j
            };
            // In a two-node graph, x1 can reach x0 iff the direct edge
            // exists. x0 itself always has a zero-length path.
            if first && (j == 0 || q & 4 != 0) && mask & (1 << i) != 0 {
                for z in 0..2 {
                    result.push([
                        format!("urn:x{i}"),
                        format!("urn:l{i}"),
                        format!("urn:y{z}"),
                    ]);
                }
            }
        }
    }
    result.sort_unstable();
    result
}

#[test]
fn every_binary_closure_and_leading_relation_preserve_exact_typed_multiplicities() {
    for q in 0..16 {
        for p in 0..16 {
            let db = store(&graph(q, p));
            for mask in 0..4 {
                for sequence in [false, true] {
                    let path = if sequence {
                        "(<urn:p>/(<urn:q>)*)"
                    } else {
                        "(<urn:q>)*"
                    };
                    let fixed = if (q + p + mask) % 2 == 0 {
                        format!("<urn:set{mask}> <urn:in> ?x")
                    } else {
                        format!("?x <urn:out> <urn:set{mask}>")
                    };
                    let text = query(&format!(
                        "?x <urn:leaf> ?leaf . {fixed} . <urn:side> <urn:pass> ?z . ?x {path} <urn:x0>"
                    ));
                    let want = expected(q, p, mask, sequence);
                    let old = evaluate(&db, &text, &MemoryBudget::new(1 << 20), false);
                    assert_eq!(bag(&old), want);
                    let [scalar, aligned] = [false, true].map(|align| {
                        let b = guarded(1 << 20, 2, 1000, align);
                        let actual = evaluate(&db, &text, &b, align);
                        assert_eq!(bag(&actual), want);
                        let r = report(&b);
                        assert_eq!(
                            r.outcome,
                            if want.is_empty() {
                                Stop::Empty
                            } else {
                                Stop::Witness
                            }
                        );
                        if !sequence || !align {
                            assert_eq!(r.spoke_seeks, 0);
                        }
                        r
                    });
                    assert_eq!(scalar.outcome, aligned.outcome);
                    assert_eq!(scalar.vertices, aligned.vertices);
                    assert_eq!(scalar.frontier_bytes, aligned.frontier_bytes);
                    assert_eq!(scalar.closure_seeks, aligned.closure_seeks);
                    assert!(aligned.work <= scalar.work);
                    assert!(aligned.leading_seeks <= scalar.leading_seeks);
                    assert!(aligned.counts + aligned.spoke_seeks <= scalar.counts);
                }
            }
        }
    }
}

#[test]
fn two_fixed_directions_and_an_incoming_free_spoke_need_one_common_center() {
    let mut s = String::from(
        "<urn:pass> <urn:g> <urn:y0> .
<urn:pass> <urn:g> <urn:y1> .
<urn:t> <urn:q> <urn:t> .\n",
    );
    for i in 0..257 {
        s.push_str(&format!(
            "<urn:x{i:03}> <urn:p> <urn:t> .
<urn:l{i:03}> <urn:leaf> <urn:x{i:03}> .\n"
        ));
        if i < 130 {
            s.push_str(&format!("<urn:a> <urn:u> <urn:x{i:03}> .\n"));
        }
        if i > 130 {
            s.push_str(&format!("<urn:x{i:03}> <urn:v> <urn:b> .\n"));
        }
    }
    let text = query(
        "<urn:a> <urn:u> ?x . ?x <urn:v> <urn:b> . ?leaf <urn:leaf> ?x . <urn:pass> <urn:g> ?z . ?x <urn:p>/<urn:q>* <urn:t>",
    );
    for match_both in [false, true] {
        if match_both {
            s.push_str("<urn:a> <urn:u> <urn:x256> .\n");
        }
        let db = store(&s);
        let old = evaluate(&db, &text, &MemoryBudget::new(1 << 20), true);
        assert_eq!(bag(&old).len(), if match_both { 2 } else { 0 });
        for align in [false, true] {
            let b = guarded(1 << 20, 1, 5000, align);
            assert_eq!(bag(&evaluate(&db, &text, &b, false)), bag(&old));
            let r = report(&b);
            assert_eq!(
                r.outcome,
                if match_both {
                    Stop::Witness
                } else {
                    Stop::Empty
                }
            );
            assert_eq!(r.frontier_bytes, 0);
            if align {
                assert!(r.spoke_seeks > 0);
                assert!(r.leading_seeks < 8);
            } else {
                assert_eq!(r.spoke_seeks, 0);
                if !match_both {
                    assert_eq!(r.leading_seeks, 258);
                }
            }
            let tight = guarded(1 << 20, 1, r.work - 1, align);
            assert_eq!(bag(&evaluate(&db, &text, &tight, true)), bag(&old));
            assert_eq!(report(&tight).outcome, Stop::WorkLimit);
        }
    }
}
