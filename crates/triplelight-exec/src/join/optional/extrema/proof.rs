//! Certify equality of the two threshold domains for each key present
//! on the left. The right BGP must rename to a subset of the left BGP.
//! Every additional left pattern may depend only on the key and fresh
//! extension variables. Its witnesses can then be held fixed while
//! substituting any right witness for the same key.
use super::{Direction, Plan};
use crate::sparql::{Expression as E, NamedNodePattern, TermPattern as T, TriplePattern};
use triplelight_rdf::Variable;

const MAX_RIGHT: usize = 6;
const MAX_LEFT: usize = 12;
type Atoms<'a> = &'a [TriplePattern];

fn variables(atoms: Atoms<'_>) -> impl Iterator<Item = &Variable> {
    atoms
        .iter()
        .flat_map(|t| [&t.subject, &t.object])
        .filter_map(|x| {
            if let T::Variable(v) = x {
                Some(v)
            } else {
                None
            }
        })
}

fn binds(atoms: Atoms<'_>, v: &Variable) -> bool {
    variables(atoms).any(|x| x == v)
}

fn pair<'a>(a: &'a E, b: &'a E) -> Option<(&'a Variable, &'a Variable)> {
    match (a, b) {
        (E::Variable(x), E::Variable(y)) if x != y => Some((x, y)),
        _ => None,
    }
}

/// Key equality may be implicit (one shared variable), explicit
/// sameTerm or value equality when the LHS key must be an IRI or blank.
fn partition<'a>(
    left: Atoms<'a>,
    right: Atoms<'a>,
    test: &'a E,
) -> Option<(&'a Variable, &'a Variable, &'a E)> {
    let mut common = variables(left).filter(|v| binds(right, v));
    if let Some(key) = common.next() {
        return common.all(|v| v == key).then_some((key, key, test));
    }
    let E::And(a, b) = test else { return None };
    let (equality, comparison) = if matches!(a.as_ref(), E::Equal(..) | E::SameTerm(..)) {
        (a.as_ref(), b.as_ref())
    } else {
        (b.as_ref(), a.as_ref())
    };
    let (E::Equal(x, y) | E::SameTerm(x, y)) = equality else {
        return None;
    };
    let (x, y) = pair(x, y)?;
    let (key, other) = if binds(left, x) { (x, y) } else { (y, x) };
    if !binds(left, key) || !binds(right, other) {
        return None;
    }
    if matches!(equality, E::Equal(..))
        && !left
            .iter()
            .any(|t| matches!(&t.subject, T::Variable(v) if v == key))
    {
        return None;
    }
    Some((key, other, comparison))
}

// At most two variables per right atom. Proof search is bounded even
// for symmetric patterns whose permutations would otherwise explode.
#[derive(Clone, Copy, Default)]
struct Rename<'a> {
    bindings: [Option<(&'a Variable, &'a Variable)>; MAX_RIGHT * 2],
    matched: u16,
}

impl<'a> Rename<'a> {
    fn bind(&mut self, source: &'a Variable, dest: &'a Variable) -> bool {
        for slot in &mut self.bindings {
            if let Some((r, l)) = *slot {
                if r == source || l == dest {
                    return r == source && l == dest;
                }
            } else {
                *slot = Some((source, dest));
                return true;
            }
        }
        false
    }

    fn term(&mut self, r: &'a T, l: &'a T) -> bool {
        match (r, l) {
            (T::Variable(x), T::Variable(y)) => self.bind(x, y),
            _ => r == l,
        }
    }

    fn covers(self, left: Atoms<'a>, right: Atoms<'a>, key: &Variable, steps: &mut usize) -> bool {
        let Some((r, rest)) = right.split_first() else {
            return left.iter().enumerate().all(|(i, atom)| {
                self.matched & (1 << i) != 0
                    || variables(std::slice::from_ref(atom))
                        .all(|v| v == key || self.bindings.iter().flatten().all(|(_, l)| *l != v))
            });
        };
        for (i, l) in left.iter().enumerate() {
            if *steps == 0 {
                return false;
            }
            *steps -= 1;
            if self.matched & (1 << i) != 0 || l.predicate != r.predicate {
                continue;
            }
            let mut next = self;
            if next.term(&r.subject, &l.subject) && next.term(&r.object, &l.object) {
                next.matched |= 1 << i;
                if next.covers(left, rest, key, steps) {
                    return true;
                }
            }
        }
        false
    }
}

impl Plan {
    pub(super) fn prove(
        left: Atoms<'_>,
        right: Atoms<'_>,
        marker: &Variable,
        test: &E,
        column: impl Fn(&Variable) -> usize,
    ) -> Option<Self> {
        if right.is_empty()
            || right.len() > MAX_RIGHT
            || left.len() > MAX_LEFT
            || left.len() < right.len()
            || !left.iter().chain(right).all(|t| {
                matches!(t.predicate, NamedNodePattern::NamedNode(_))
                    && [&t.subject, &t.object]
                        .iter()
                        .all(|p| matches!(p, T::Variable(_) | T::NamedNode(_) | T::Literal(_)))
            })
            || binds(left, marker)
            || !binds(right, marker)
        {
            return None;
        }
        let (key, other, comparison) = partition(left, right, test)?;
        let (lo, hi) = match comparison {
            E::Less(a, b) => pair(a, b)?,
            E::Greater(a, b) => pair(b, a)?,
            _ => return None,
        };
        let (value, witness, direction) = if binds(left, hi) {
            (hi, lo, Direction::Minimum)
        } else {
            (lo, hi, Direction::Maximum)
        };
        if key == value || other == witness || !binds(left, value) || !binds(right, witness) {
            return None;
        }
        let mut rename = Rename::default();
        if !rename.bind(other, key)
            || !rename.bind(witness, value)
            || !rename.covers(left, right, key, &mut 512)
        {
            return None;
        }
        Some(Self {
            key: column(key),
            value: column(value),
            direction,
        })
    }
}
