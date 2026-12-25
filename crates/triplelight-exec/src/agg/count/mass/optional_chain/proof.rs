//! Recognize one two-edge chain of separate left joins. Every other
//! optional arm is independent or fully fixed by the mandatory side.
use super::super::{MAX_ATOMS, Spoke};
use crate::pattern::Slot;
use crate::sparql::{GraphPattern, NamedNodePattern, TermPattern, TriplePattern};
use triplelight_rdf::Variable;

// Sixteen root descriptors plus the link and tail held by value.
// No bit mask indexes this syntax array.
const LIMIT: usize = MAX_ATOMS + 2;

pub(super) struct Shape<'a> {
    mandatory: &'a [TriplePattern],
    independent: [Option<&'a TriplePattern>; LIMIT],
    root: &'a Variable,
    link: &'a TriplePattern,
    tail: &'a TriplePattern,
    child: &'a Variable,
}

fn variable(term: &TermPattern) -> Option<Option<&Variable>> {
    match term {
        TermPattern::Variable(v) => Some(Some(v)),
        TermPattern::NamedNode(_) | TermPattern::Literal(_) => Some(None),
        _ => None,
    }
}

fn ends(p: &TriplePattern) -> Option<[Option<&Variable>; 2]> {
    if !matches!(p.predicate, NamedNodePattern::NamedNode(_)) || p.subject == p.object {
        return None;
    }
    Some([variable(&p.subject)?, variable(&p.object)?])
}

impl<'a> Shape<'a> {
    pub(super) fn recognize(mut body: &'a GraphPattern) -> Option<Self> {
        let mut arms = [None; LIMIT];
        let mut n = 0;
        while let GraphPattern::LeftJoin {
            left,
            right,
            expression: None,
        } = body
        {
            let GraphPattern::Bgp { patterns } = right.as_ref() else {
                return None;
            };
            let [p] = patterns.as_slice() else {
                return None;
            };
            *arms.get_mut(n)? = Some(p);
            n += 1;
            body = left;
        }
        let GraphPattern::Bgp { patterns } = body else {
            return None;
        };
        if n < 2 || patterns.len() > LIMIT - n {
            return None;
        }
        let root = variable(&patterns.first()?.subject)??;
        let mut seen = [None; LIMIT + 1];
        seen[0] = Some(root);
        for (i, p) in patterns.iter().enumerate() {
            let [s, o] = ends(p)?;
            if s != Some(root) || o.is_some() && seen.contains(&o) {
                return None;
            }
            seen[i + 1] = o;
        }

        let first = 1 + patterns.len();
        let mut independent: [Option<&TriplePattern>; LIMIT] = [None; LIMIT];
        let mut chain = None;
        for (i, p) in arms[..n].iter().flatten().rev().copied().enumerate() {
            let pair = ends(p)?;
            if pair
                .iter()
                .all(|v| v.is_none() || seen[..first].contains(v))
            {
                // A fully fixed singleton preserves its left mapping once.
                continue;
            }
            let [Some(s), Some(o)] = pair else {
                return None;
            };
            let (parent, child) = match (seen.contains(&Some(s)), seen.contains(&Some(o))) {
                (true, false) => (s, o),
                (false, true) => (o, s),
                _ => return None,
            };
            seen[first + i] = Some(child);
            if s == root {
                independent[i] = Some(p);
                continue;
            }
            if chain.is_some() {
                return None;
            }
            // Only a fresh child from an earlier root arm can be nullable.
            let link = independent[..i]
                .iter_mut()
                .find(|entry| {
                    entry.is_some_and(
                        |t| matches!(&t.object, TermPattern::Variable(v) if v == parent),
                    )
                })?
                .take()?;
            chain = Some((link, p, parent));
        }
        let (link, tail, child) = chain?;
        Some(Self {
            mandatory: patterns,
            independent,
            root,
            link,
            tail,
            child,
        })
    }

    /// Width before dictionary access. The link and tail are fixed
    /// stack values. Every independent occurrence needs its own degree.
    pub(super) fn width(&self) -> usize {
        self.mandatory.len() + self.independent.iter().flatten().count()
    }

    pub(super) fn compile(
        &self,
        column: impl Fn(&Variable) -> usize,
        slots: impl Fn(&TriplePattern) -> [Slot; 3],
        buffer: &mut Vec<Spoke>,
    ) -> (usize, Spoke, Spoke) {
        let root = column(self.root);
        buffer.extend(self.mandatory.iter().map(|p| Spoke::new(slots(p), root, 0)));
        for (i, arm) in self.independent.iter().flatten().enumerate() {
            let spoke = Spoke::new(slots(arm), root, (i + 1) as u8);
            // An unresolved independent singleton contributes one row.
            if spoke.can_repeat() {
                buffer.push(spoke);
            }
        }
        let link = Spoke::new(slots(self.link), root, 0);
        let tail = Spoke::new(slots(self.tail), column(self.child), 0);
        (self.mandatory.len(), link, tail)
    }
}
