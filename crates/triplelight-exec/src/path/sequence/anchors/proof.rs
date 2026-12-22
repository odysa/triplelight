//! Certify the variable partition first, then resolve the dictionary.
//! The parser expands a sequence into a triple and a path sharing a
//! blank node. That blank is a bag witness, never a projected column.
use super::{ARMS, Component, EDGES, Link, Plan, Spoke, Target};
use crate::{
    model::{Perm, TermId},
    pattern::Slot,
    sparql::{
        GraphPattern, NamedNodePattern, PropertyPathExpression as Path, TermPattern as Term,
        TriplePattern,
    },
};
use triplelight_rdf::Variable;

#[derive(Default)]
struct Atoms<'a> {
    triples: [Option<&'a TriplePattern>; EDGES],
    paths: [Option<&'a GraphPattern>; ARMS],
}

impl<'a> Atoms<'a> {
    fn collect(&mut self, node: &'a GraphPattern, depth: u8) -> Option<()> {
        if depth > 32 {
            return None;
        }
        match node {
            GraphPattern::Join { left, right } => {
                self.collect(left, depth + 1)?;
                self.collect(right, depth + 1)?;
            }
            GraphPattern::Bgp { patterns } => {
                for t in patterns {
                    if !matches!(t.predicate, NamedNodePattern::NamedNode(_)) {
                        return None;
                    }
                    *self.triples.iter_mut().find(|t| t.is_none())? = Some(t);
                }
            }
            GraphPattern::Path { .. } => {
                *self.paths.iter_mut().find(|p| p.is_none())? = Some(node);
            }
            _ => return None,
        }
        Some(())
    }

    /// A second incident triple is forbidden, even if its other
    /// endpoint would otherwise be a fresh private leaf.
    fn root(&self, mid: &Term) -> Option<(usize, &'a Variable)> {
        let mut found = None;
        for (i, t) in self.triples.iter().flatten().enumerate() {
            let Some((v, _)) = incident(t, |x| x == mid) else {
                if &t.subject == mid {
                    return None;
                }
                continue;
            };
            let Term::Variable(root) = v else { return None };
            if found.replace((i, root)).is_some() {
                return None;
            }
        }
        found
    }
}

/// Name of the non-root endpoint and the index with that endpoint last.
fn incident(t: &TriplePattern, key: impl Fn(&Term) -> bool) -> Option<(&Term, Perm)> {
    match (key(&t.subject), key(&t.object)) {
        (true, false) => Some((&t.object, Perm::Pso)),
        (false, true) => Some((&t.subject, Perm::Pos)),
        _ => None,
    }
}

/// One fixed driving endpoint and its projected root. Blank labels
/// are variables in this algebra and never qualify as constants.
fn direct(t: &TriplePattern) -> Option<(&Variable, &Term, Perm)> {
    use Term::{Literal, NamedNode, Variable};
    match (&t.subject, &t.object) {
        (fixed @ (NamedNode(_) | Literal(_)), Variable(v)) => Some((v, fixed, Perm::Pso)),
        (Variable(v), fixed @ (NamedNode(_) | Literal(_))) => Some((v, fixed, Perm::Pos)),
        _ => None,
    }
}

fn anchor(node: &GraphPattern) -> Option<(&Term, &Term, bool)> {
    let GraphPattern::Path {
        subject, object, ..
    } = node
    else {
        return None;
    };
    use Term::{BlankNode, Literal, NamedNode};
    match (subject, object) {
        (BlankNode(_), NamedNode(_) | Literal(_)) => Some((subject, object, true)),
        (NamedNode(_) | Literal(_), BlankNode(_)) => Some((object, subject, false)),
        _ => None,
    }
}

// Only resolve bounded expressions, including e.g. ^(p+) and (^p)+.
fn closure(path: &Path) -> bool {
    let link = |q: &Path| match q {
        Path::Reverse(inner) => matches!(inner.as_ref(), Path::NamedNode(_)),
        Path::NamedNode(_) => true,
        _ => false,
    };
    let body = match path {
        Path::Reverse(inner) => inner.as_ref(),
        other => other,
    };
    match body {
        Path::ZeroOrMore(inner) | Path::OneOrMore(inner) => link(inner),
        _ => false,
    }
}

fn fixed(slot: Slot) -> Option<Option<TermId>> {
    if let Slot::Const(id) = slot {
        Some(id)
    } else {
        None
    }
}

impl Plan {
    pub(super) fn prove(
        body: &GraphPattern,
        projection: Option<&[Variable]>,
        mixed: bool,
        term: impl Fn(&Term) -> Slot,
        predicate: impl Fn(&TriplePattern) -> Slot,
        walk: impl Fn(&Path, bool) -> Option<super::Walk>,
    ) -> Option<Self> {
        let mut atoms = Atoms::default();
        atoms.collect(body, 0)?;
        let walks = atoms.paths.iter().flatten().count();
        if walks == 0 || (!mixed && walks < 2) {
            return None;
        }

        // Roots precede private leaves. Each prefix must belong to a
        // different closure. Variable equality and existential blank
        // identity are deliberately checked in separate name spaces.
        let mut variables = [None; EDGES];
        let mut prefixes = [None; ARMS];
        for (i, node) in atoms.paths.iter().flatten().enumerate() {
            let GraphPattern::Path { path, .. } = node else {
                return None;
            };
            let (mid, _, _) = anchor(node)?;
            let (prefix, root) = atoms.root(mid)?;
            if !closure(path) || prefixes.contains(&Some(prefix)) || variables.contains(&Some(root))
            {
                return None;
            }
            variables[i] = Some(root);
            prefixes[i] = Some(prefix);
        }

        let mut n = walks;
        if mixed {
            // Assign fixed roots before any leaves. A later edge
            // between two assigned roots is rejected by incident.
            for (j, t) in atoms.triples.iter().flatten().enumerate() {
                let Some((v, ..)) = direct(t) else { continue };
                if !variables.contains(&Some(v)) {
                    *prefixes.get_mut(n)? = Some(j);
                    variables[n] = Some(v);
                    n += 1;
                }
            }
            if n == walks {
                return None;
            }
        }

        let mut pending = [None; EDGES];
        let mut width = n;
        for (j, &triple) in atoms.triples.iter().flatten().enumerate() {
            if prefixes.contains(&Some(j)) {
                continue;
            }
            let owner = |term: &Term| match term {
                Term::Variable(v) => variables[..n].iter().position(|r| *r == Some(v)),
                _ => None,
            };
            let (other, perm) = incident(triple, |term| owner(term).is_some())?;
            let index = owner(&triple.subject).or_else(|| owner(&triple.object))?;
            pending[j] = Some((index, perm, other));
            match other {
                Term::Variable(v) if !variables.contains(&Some(v)) => {
                    variables[width] = Some(v);
                    width += 1;
                }
                Term::NamedNode(_) | Term::Literal(_) => {}
                _ => return None,
            }
        }

        // All roots and leaves must be visible once in SELECT. COUNT
        // has no projected input columns and uses only the cardinalities.
        if let Some(cols) = projection
            && (cols.len() != width || variables.iter().flatten().any(|v| !cols.contains(v)))
        {
            return None;
        }
        let column =
            |v: &Variable| projection.map_or(Some(0), |cols| cols.iter().position(|c| c == v));
        let link = |t: &TriplePattern, perm| {
            Some(Link {
                perm,
                predicate: fixed(predicate(t))?,
            })
        };
        let mut plan = Self {
            width,
            ..Self::default()
        };
        for (i, node) in atoms.paths.iter().flatten().enumerate() {
            let GraphPattern::Path { path, .. } = node else {
                return None;
            };
            let (mid, end, reverse) = anchor(node)?;
            let t = atoms.triples[prefixes[i]?]?;
            let (_, perm) = incident(t, |term| term == mid)?;
            plan.parts[i] = Some(Component {
                anchor: fixed(term(end))?,
                walk: Some(walk(path, reverse)?),
                prefix: link(t, perm)?,
                column: column(variables[i]?)?,
            });
        }
        for (i, &prefix) in prefixes.iter().enumerate().take(n).skip(walks) {
            let triple = atoms.triples[prefix?]?;
            let (v, end, perm) = direct(triple)?;
            plan.parts[i] = Some(Component {
                anchor: fixed(term(end))?,
                walk: None,
                prefix: link(triple, perm)?,
                column: column(v)?,
            });
        }
        for (j, extra) in pending.into_iter().enumerate() {
            let Some((owner, perm, other)) = extra else {
                continue;
            };
            let target = match other {
                Term::Variable(v) => Target::Leaf(column(v)?),
                _ => Target::Guard(fixed(term(other))?),
            };
            plan.spokes[j] = Some(Spoke {
                owner,
                target,
                link: link(atoms.triples[j]?, perm)?,
            });
        }
        Some(plan)
    }
}

/// Private packet from docs.vldb.product_bags.parity. Syntax only.
/// The placeholder walk and dictionary slots do no graph I/O.
#[test]
#[ignore = "requires the pinned WDBench scope packet"]
fn mixed_product_scope() {
    use crate::sparql::Query;
    use sha2::{Digest, Sha256};
    let data = std::fs::read_to_string(std::env::var_os("WDBENCH_MIXED_PACKET").unwrap()).unwrap();
    use std::fmt::Write;
    let mut sha = String::with_capacity(64);
    for octet in Sha256::digest(data.as_bytes()) {
        write!(&mut sha, "{octet:02x}").unwrap();
    }
    assert_eq!(
        sha,
        "ddd637308a308c0c8657758ced1caf5417faa28358127f93952701f22808435e"
    );
    let mut counts = [0usize; 4];
    for line in data.lines() {
        let (flag, text) = line.split_once('\t').unwrap();
        let wanted = match flag {
            "0" => false,
            "1" => true,
            _ => panic!("invalid label"),
        };
        let Ok(Query::Select {
            pattern,
            dataset: None,
            ..
        }) = crate::sparql::parse_query(text, None)
        else {
            panic!("unexpected scope in pinned SELECT");
        };
        let accepted = match &pattern {
            GraphPattern::Project { inner, variables }
                if matches!(inner.as_ref(), GraphPattern::Join { .. }) =>
            {
                Plan::prove(
                    inner,
                    Some(variables),
                    true,
                    |_| Slot::Const(None),
                    |_| Slot::Const(None),
                    |_, reverse| {
                        Some(super::Walk {
                            predicate: None,
                            reverse,
                            zero: false,
                            once: false,
                        })
                    },
                )
                .is_some()
            }
            _ => false,
        };
        counts[2 * usize::from(wanted) + usize::from(accepted)] += 1;
    }
    assert_eq!(counts, [2555, 0, 0, 103]);
}
