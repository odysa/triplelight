//! Admit one connected path from the sole constant to one or two
//! visible terminal columns. Interior blanks are existential variables,
//! including the fresh connectors introduced by sequence lowering.
use crate::sparql::{
    GraphPattern as Pattern, NamedNodePattern, PropertyPathExpression as Path, TermPattern as Slot,
};
use triplelight_rdf::{NamedNode, Variable};

const MAX: usize = 8;

#[derive(Clone, Copy)]
pub(super) struct Link<'a> {
    pub(super) predicate: &'a NamedNode,
    pub(super) inverse: bool,
}

impl<'a> Link<'a> {
    fn star(path: &'a Path) -> Option<Self> {
        let Path::ZeroOrMore(inner) = path else {
            return None;
        };
        let (item, inverse) = match inner.as_ref() {
            Path::Reverse(link) => (link.as_ref(), true),
            link => (link, false),
        };
        let Path::NamedNode(predicate) = item else {
            return None;
        };
        Some(Self { predicate, inverse })
    }
}

#[derive(Clone, Copy)]
pub(super) enum Step<'a> {
    Edge(Link<'a>),
    Star(Link<'a>, Option<Link<'a>>),
}

impl<'a> Step<'a> {
    fn path(path: &'a Path) -> Option<Self> {
        match path {
            Path::Alternative(a, b) => Some(Self::Star(Link::star(a)?, Some(Link::star(b)?))),
            Path::Reverse(inner) => Some(Self::Star(Link::star(inner)?, None).reverse()),
            _ => Some(Self::Star(Link::star(path)?, None)),
        }
    }

    fn reverse(self) -> Self {
        let turn = |link: Link<'a>| Link {
            inverse: !link.inverse,
            ..link
        };
        match self {
            Self::Edge(a) => Self::Edge(turn(a)),
            Self::Star(a, b) => Self::Star(turn(a), b.map(turn)),
        }
    }
}

#[derive(Clone, Copy)]
struct Atom<'a>(&'a Slot, Step<'a>, &'a Slot);

struct Conditions<'a> {
    atoms: [Option<Atom<'a>>; MAX],
    len: usize,
    anchor: Option<&'a Slot>,
}

impl<'a> Conditions<'a> {
    fn append(&mut self, atom: Atom<'a>) -> Option<()> {
        if atom.0 == atom.2 {
            return None;
        }
        for endpoint in [atom.0, atom.2] {
            match endpoint {
                Slot::Variable(_) | Slot::BlankNode(_) => {}
                Slot::NamedNode(_) | Slot::Literal(_) if self.anchor.is_none() => {
                    self.anchor = Some(endpoint)
                }
                _ => return None,
            }
        }
        *self.atoms.get_mut(self.len)? = Some(atom);
        self.len += 1;
        Some(())
    }

    fn collect(&mut self, root: &'a Pattern, depth: usize) -> Option<()> {
        if depth >= MAX {
            return None;
        }
        match root {
            Pattern::Join { left, right } => {
                self.collect(left, depth + 1)?;
                self.collect(right, depth + 1)
            }
            Pattern::Bgp { patterns } if !patterns.is_empty() => {
                for triple in patterns {
                    let NamedNodePattern::NamedNode(predicate) = &triple.predicate else {
                        return None;
                    };
                    let edge = Step::Edge(Link {
                        predicate,
                        inverse: false,
                    });
                    self.append(Atom(&triple.subject, edge, &triple.object))?;
                }
                Some(())
            }
            Pattern::Path {
                subject,
                path,
                object,
            } => self.append(Atom(subject, Step::path(path)?, object)),
            _ => None,
        }
    }

    /// Demand exactly one unused incident edge. A cycle would have
    /// provided a second choice upon the first visit to its junction.
    fn take(&mut self, start: &Slot) -> Option<(Step<'a>, &'a Slot)> {
        let mut found = None;
        for candidate in &mut self.atoms[..self.len] {
            let Some(Atom(s, step, o)) = *candidate else {
                continue;
            };
            let next = if start == s {
                (step, o)
            } else if start == o {
                (step.reverse(), s)
            } else {
                continue;
            };
            if found.replace(next).is_some() {
                return None;
            }
            *candidate = None;
        }
        found
    }
}

#[derive(Clone, Copy)]
pub(super) enum Columns {
    Last,
    Both,
    Swapped,
}

pub(super) struct Plan<'a> {
    anchor: &'a Slot,
    steps: [Option<Step<'a>>; MAX],
    projected: &'a [Variable],
    columns: Columns,
}

impl<'a> Plan<'a> {
    pub(super) fn compile(root: &'a Pattern) -> Option<Self> {
        let Pattern::Project { inner, variables } = root else {
            return None;
        };
        let width = variables.len();
        if !(1..=2).contains(&width) {
            return None;
        }
        let mut graph = Conditions {
            atoms: [None; MAX],
            len: 0,
            anchor: None,
        };
        graph.collect(inner, 0)?;
        // Leave short paths to existing edge plans. The first binding must
        // be a graph node to participate in the adjacent relation.
        if graph.len < 3 {
            return None;
        }
        let anchor = graph.anchor?;
        let mut at = anchor;
        let mut columns = Columns::Last;
        let mut steps = [None; MAX];
        let mut closure = false;
        for (i, entry) in steps[..graph.len].iter_mut().enumerate() {
            let (step, next) = graph.take(at)?;
            closure |= matches!(step, Step::Star(..));
            *entry = Some(step);
            let left = graph.len - i;
            match next {
                Slot::BlankNode(_) if left > width => {}
                Slot::Variable(v) if left == 2 && width == 2 => {
                    columns = if v == &variables[0] {
                        Columns::Both
                    } else if v == &variables[1] {
                        Columns::Swapped
                    } else {
                        return None;
                    };
                }
                Slot::Variable(v) if left == 1 => {
                    let index = usize::from(matches!(columns, Columns::Both));
                    if v != &variables[index] {
                        return None;
                    }
                }
                _ => return None,
            }
            at = next;
        }
        closure.then_some(Self {
            anchor,
            steps,
            projected: variables,
            columns,
        })
    }

    pub(super) fn anchor(&self) -> &'a Slot {
        self.anchor
    }

    pub(super) fn steps(&self) -> impl Iterator<Item = Step<'a>> {
        self.steps.iter().flatten().copied()
    }

    pub(super) fn result(&self) -> (Columns, &'a [Variable]) {
        (self.columns, self.projected)
    }
}
