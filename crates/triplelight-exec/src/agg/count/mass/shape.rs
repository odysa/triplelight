//! The mask indexes only patterns, even when many variables are hidden.
use super::MAX_ATOMS;
use crate::sparql::{GraphPattern, NamedNodePattern, TermPattern, TriplePattern};
use triplelight_rdf::Variable;

#[derive(Clone, Copy)]
struct Atom<'a> {
    pattern: &'a TriplePattern,
    group: u8,
    columns: [Option<usize>; 2],
}

impl Atom<'_> {
    fn contains(self, key: usize) -> bool {
        self.columns.contains(&Some(key))
    }
}

#[derive(Clone, Copy)]
struct Component {
    root: usize,
    mask: u16,
}

/// Compile no dictionary constants until all components have passed.
pub(super) struct Proof<'a> {
    atoms: [Option<Atom<'a>>; MAX_ATOMS],
    len: usize,
    components: [Option<Component>; MAX_ATOMS],
    count: usize,
}

impl<'a> Proof<'a> {
    pub(super) fn recognize(
        mut body: &'a GraphPattern,
        col: impl Fn(&Variable) -> usize,
    ) -> Option<Self> {
        let mut groups = [None; MAX_ATOMS];
        let mut arms = 0usize;
        while let GraphPattern::LeftJoin {
            left,
            right,
            expression: None,
        } = body
        {
            let GraphPattern::Bgp { patterns } = right.as_ref() else {
                return None;
            };
            arms += 1;
            if patterns.is_empty() || arms >= MAX_ATOMS {
                return None;
            }
            groups[arms] = Some(patterns.as_slice());
            body = left;
        }
        let GraphPattern::Bgp { patterns } = body else {
            return None;
        };
        if patterns.is_empty() || (arms == 0 && patterns.len() < 3) {
            return None;
        }
        groups[0] = Some(patterns.as_slice());
        groups[1..arms + 1].reverse();
        let mut proof = Self {
            atoms: [None; MAX_ATOMS],
            len: 0,
            components: [None; MAX_ATOMS],
            count: 0,
        };
        let variable = |t: &TermPattern| match t {
            TermPattern::Variable(v) => Some(Some(col(v))),
            TermPattern::NamedNode(_) | TermPattern::Literal(_) => Some(None),
            _ => None,
        };
        for (group, triples) in groups.into_iter().flatten().enumerate() {
            for pattern in triples {
                if proof.len == MAX_ATOMS
                    || !matches!(pattern.predicate, NamedNodePattern::NamedNode(_))
                {
                    return None;
                }
                let columns = [variable(&pattern.subject)?, variable(&pattern.object)?];
                if columns[0] == columns[1] {
                    return None;
                }
                proof.atoms[proof.len] = Some(Atom {
                    pattern,
                    columns,
                    group: group as u8,
                });
                proof.len += 1;
            }
        }
        // The current evaluator already handles connected mandatory stars
        // and products of independent single patterns.
        let mut covered = 0u16;
        for (index, atom) in proof.atoms.iter().flatten().enumerate() {
            if covered & (1 << index) != 0 {
                continue;
            }
            let star = atom
                .columns
                .into_iter()
                .flatten()
                .find_map(|root| proof.component(root))?;
            covered |= star.mask;
            proof.components[proof.count] = Some(star);
            proof.count += 1;
        }
        if arms == 0 && (proof.count == 1 || proof.count == proof.len) {
            return None;
        }
        Some(proof)
    }

    /// Every leaf must be private across the entire query. Each OPTIONAL
    /// group belongs to one star. Its key must be certainly bound on the
    /// mandatory side. Nullable keys can be populated on a later match.
    fn component(&self, root: usize) -> Option<Component> {
        let mut mask = 0u16;
        let mut groups = 0u16;
        for (i, atom) in self.atoms.iter().flatten().enumerate() {
            if !atom.contains(root) {
                continue;
            }
            for leaf in atom.columns.into_iter().flatten().filter(|&v| v != root) {
                if self
                    .atoms
                    .iter()
                    .flatten()
                    .filter(|a| a.contains(leaf))
                    .count()
                    != 1
                {
                    return None;
                }
            }
            groups |= 1 << atom.group;
            mask |= 1 << i;
        }
        if groups & 1 == 0
            || self
                .atoms
                .iter()
                .flatten()
                .any(|a| a.group != 0 && groups & (1 << a.group) != 0 && !a.contains(root))
        {
            return None;
        }
        Some(Component { mask, root })
    }

    pub(super) fn width(&self) -> usize {
        self.components
            .iter()
            .flatten()
            .map(|c| c.mask.count_ones() as usize)
            .max()
            .unwrap_or(0)
    }

    /// Upper bound before any dictionary access. A compiled constant
    /// can remove a posting, never introduce another repeatable one.
    pub(super) fn union_width(&self, joined: bool) -> usize {
        let mut width = 0;
        self.visit(|_, atoms| {
            let (mut base, mut optional, mut binary) = (0, 0, 0);
            for (triple, group) in atoms {
                if group == 0 {
                    base += 1;
                } else {
                    optional += 1;
                    if matches!(triple.subject, TermPattern::Variable(_))
                        && matches!(triple.object, TermPattern::Variable(_))
                    {
                        binary += 1;
                    }
                }
            }
            if (base == 1 && binary > 1) || (joined && base > 1 && binary > 0) {
                width = width.max(optional);
            }
            true
        });
        width
    }

    pub(super) fn visit(
        &self,
        mut apply: impl FnMut(usize, &mut dyn Iterator<Item = (&'a TriplePattern, u8)>) -> bool,
    ) {
        for c in self.components.iter().flatten() {
            let mut atoms = self
                .atoms
                .iter()
                .flatten()
                .enumerate()
                .filter_map(|(i, a)| (c.mask & (1 << i) != 0).then_some((a.pattern, a.group)));
            if !apply(c.root, &mut atoms) {
                break;
            }
        }
    }
}
