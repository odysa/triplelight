//! Classify parsed path sites in left-to-right algebra order without executing them.
//! Read one SELECT per line. Never print a query, term, variable or parser error.
use std::collections::HashSet;
use std::io::{self, BufRead};
use triplelight_sparql::{
    GraphPattern as G, NamedNodePattern, PropertyPathExpression as P, Query, TermPattern as T,
    parse_query,
};

fn endpoint(t: &T) -> bool {
    matches!(t, T::Variable(_) | T::BlankNode(_))
}

fn strip(mut path: &P) -> (&P, bool) {
    let mut inverse = false;
    while let P::Reverse(next) = path {
        path = next;
        inverse = !inverse;
    }
    (path, inverse)
}

fn expression(path: &P) -> &'static str {
    let (closure, reverse) = strip(path);
    let child = match closure {
        P::OneOrMore(q) | P::ZeroOrMore(q) => q,
        P::ZeroOrOne(_) => return "optional",
        P::Sequence(..) => return "sequence",
        P::Alternative(..) => return "alternative",
        _ => return "other",
    };
    let (link, inverted) = strip(child);
    if !matches!(link, P::NamedNode(_)) {
        return "composite";
    }
    match (matches!(closure, P::OneOrMore(_)), reverse ^ inverted) {
        (true, false) => "plus",
        (true, true) => "inverse_plus",
        (false, false) => "star",
        (false, true) => "inverse_star",
    }
}

#[derive(Default)]
struct Plan {
    triples: usize,
    sites: Vec<(&'static str, &'static str)>,
}

impl Plan {
    fn visit(&mut self, node: &G, bound: &mut HashSet<T>) -> Option<()> {
        match node {
            G::Join { left, right } => {
                self.visit(left, bound)?;
                self.visit(right, bound)?;
            }
            G::LeftJoin { left, right, .. } => {
                self.visit(left, bound)?;
                // Right-only variables need not survive the OPTIONAL.
                self.visit(right, &mut bound.clone())?;
            }
            G::Bgp { patterns } => {
                self.triples += patterns.len();
                for p in patterns {
                    bound.extend(
                        [&p.subject, &p.object]
                            .into_iter()
                            .filter(|t| endpoint(t))
                            .cloned(),
                    );
                    if let NamedNodePattern::Variable(v) = &p.predicate {
                        bound.insert(T::Variable(v.clone()));
                    }
                }
            }
            G::Path {
                subject,
                path,
                object,
            } => {
                let shape = if !endpoint(subject) || !endpoint(object) {
                    "fixed"
                } else if subject == object {
                    "same"
                } else {
                    match (bound.contains(subject), bound.contains(object)) {
                        (true, true) => "both",
                        (true, false) => "source",
                        (false, true) => "target",
                        (false, false) => "neither",
                    }
                };
                self.sites.push((expression(path), shape));
                bound.extend(
                    [subject, object]
                        .into_iter()
                        .filter(|t| endpoint(t))
                        .cloned(),
                );
            }
            _ => return None,
        }
        Some(())
    }
}

fn classify(query: &str) -> Option<Plan> {
    let Query::Select { pattern, .. } = parse_query(query, None).ok()? else {
        return None;
    };
    let G::Project { inner, .. } = &pattern else {
        return None;
    };
    let mut plan = Plan::default();
    plan.visit(inner, &mut HashSet::new())?;
    Some(plan)
}

fn main() {
    for (index, line) in io::stdin().lock().lines().enumerate() {
        let Some(plan) = line.ok().and_then(|q| classify(&q)) else {
            eprintln!("Unsupported algebra at input {}", index + 1);
            std::process::exit(1);
        };
        let mut output = format!("{}", plan.triples);
        for (expression, shape) in plan.sites {
            output.push_str(&format!(" {expression}/{shape}"));
        }
        println!("{output}");
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plan(body: &str) -> Plan {
        classify(&format!("SELECT * WHERE {{ {body} }}")).expect("test algebra")
    }

    #[test]
    fn left_input_and_parser_lowering() {
        let p = plan("?x <urn:p>/<urn:q> ?y . ?x <urn:r>+ ?y");
        assert_eq!(p.triples, 2);
        assert_eq!(p.sites, [("plus", "both")]);
        let p = plan("?x <urn:a>* ?y . ?x (^<urn:p>)* ?y");
        assert_eq!(p.sites, [("star", "neither"), ("inverse_star", "both")]);
    }

    #[test]
    fn fixed_same_and_compound_are_controls() {
        assert_eq!(plan("?x <urn:p>+ ?x").sites, [("plus", "same")]);
        assert_eq!(plan("<urn:a> <urn:p>* ?b").sites, [("star", "fixed")]);
        let p = plan("?s <urn:p> ?o . ?s (<urn:a>|<urn:b>)+ ?o");
        assert_eq!(p.sites, [("composite", "both")]);
        assert!(classify("ASK {}").is_none());
        assert!(classify("SELECT * WHERE { ?s <urn:p> ?o FILTER(false) }").is_none());
    }

    #[test]
    fn optional_can_bind_its_left_but_cannot_guarantee_its_right() {
        let p = plan("?x <urn:p> ?y OPTIONAL { ?x <urn:q>* ?z } ?x <urn:r>+ ?z");
        assert_eq!(p.sites, [("star", "source"), ("plus", "source")]);
    }
}
