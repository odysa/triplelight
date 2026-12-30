//! Structural proof shared by the scalar COUNT and SELECT consumers.
//! Neither can use nullable leaves as keys of later arms.
pub(crate) const MAX_ATOMS: usize = 16;

use crate::sparql::{GraphPattern, NamedNodePattern, TermPattern, TriplePattern};
use triplelight_rdf::Variable;

#[derive(Clone, Copy)]
struct Atom<'a> {
    pattern: &'a TriplePattern,
    group: u8,
    columns: [Option<usize>; 2],
}

impl<'a> Atom<'a> {
    // A triple has exactly one private variable, or it tests a constant
    // at the root. Reject self-equality and ground triples here.
    fn new(
        pattern: &'a TriplePattern,
        group: u8,
        col: &impl Fn(&Variable) -> usize,
    ) -> Option<Self> {
        if !matches!(pattern.predicate, NamedNodePattern::NamedNode(_)) {
            return None;
        }
        let variable = |t: &TermPattern| match t {
            TermPattern::Variable(v) => Some(Some(col(v))),
            TermPattern::NamedNode(_) | TermPattern::Literal(_) => Some(None),
            _ => None,
        };
        let columns = [variable(&pattern.subject)?, variable(&pattern.object)?];
        (columns[0] != columns[1]).then_some(Self {
            pattern,
            group,
            columns,
        })
    }

    fn contains(self, key: usize) -> bool {
        self.columns.contains(&Some(key))
    }
}

#[derive(Clone, Copy)]
struct Component {
    root: usize,
    mask: u16,
}

impl Component {
    // Iterate only this star's set bits. Across the whole proof we now
    // enumerate each atom exactly once per pass, in original group order.
    fn members<'a, 'b>(
        self,
        atoms: &'b [Option<Atom<'a>>; MAX_ATOMS],
    ) -> impl Iterator<Item = (&'a TriplePattern, u8)> + 'b
    where
        'a: 'b,
    {
        let mut pending = self.mask;
        std::iter::from_fn(move || {
            if pending == 0 {
                return None;
            }
            let i = pending.trailing_zeros() as usize;
            pending &= pending - 1;
            let atom = atoms[i].expect("component refers to a checked atom");
            Some((atom.pattern, atom.group))
        })
    }
}

// The mandatory BGP must be first. Only left-deep, filter-free
// OPTIONALs on nonempty BGPs admit this unambiguous group numbering.
fn groups(mut body: &GraphPattern) -> Option<[Option<&[TriplePattern]>; MAX_ATOMS]> {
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
    Some(groups)
}

/// Compile no dictionary constants until all components have passed.
pub(crate) struct Proof<'a> {
    atoms: [Option<Atom<'a>>; MAX_ATOMS],
    len: usize,
    components: [Option<Component>; MAX_ATOMS],
    count: usize,
}

impl<'a> Proof<'a> {
    pub(crate) fn recognize(
        body: &'a GraphPattern,
        col: impl Fn(&Variable) -> usize,
    ) -> Option<Self> {
        let groups = groups(body)?;
        let mandatory_only = groups[1].is_none();
        let mut proof = Self {
            atoms: [None; MAX_ATOMS],
            len: 0,
            components: [None; MAX_ATOMS],
            count: 0,
        };
        for (group, triples) in groups.into_iter().flatten().enumerate() {
            for pattern in triples {
                let atom = proof.atoms.get_mut(proof.len)?;
                *atom = Some(Atom::new(pattern, group as u8, &col)?);
                proof.len += 1;
            }
        }
        proof.partition()?;
        // Existing mandatory paths cover one connected component and
        // fully independent one-atom components.
        if mandatory_only && (proof.count == 1 || proof.count == proof.len) {
            return None;
        }
        Some(proof)
    }

    // An atom may expose at most one variable to any other atom, even
    // across arms. A disconnected singleton can use either variable.
    fn center(&self, atom: Atom<'a>) -> Option<usize> {
        let mut repeated = atom.columns.into_iter().flatten().filter(|&v| {
            self.atoms
                .iter()
                .flatten()
                .filter(|a| a.contains(v))
                .nth(1)
                .is_some()
        });
        let root = repeated
            .next()
            .or_else(|| atom.columns.into_iter().flatten().next())?;
        repeated.next().is_none().then_some(root)
    }

    // The physical input is flat and mandatory atoms come first.
    // A new star can only begin in that prefix. A nullable key
    // introduced in one OPTIONAL must never drive the next.
    fn attach(&mut self, root: usize, mandatory: bool) -> Option<&mut Component> {
        let slot = self
            .components
            .iter()
            .position(|c| c.is_none_or(|s| s.root == root))?;
        let entry = &mut self.components[slot];
        if entry.is_none() {
            if !mandatory {
                return None;
            }
            *entry = Some(Component { root, mask: 0 });
            self.count += 1;
        }
        entry.as_mut()
    }

    // Roots and ownership are resolved independently of which candidate
    // leaf happened to occur first. Check every OPTIONAL as a unit.
    fn partition(&mut self) -> Option<()> {
        let mut owners = [None; MAX_ATOMS];
        for i in 0..self.len {
            let atom = self.atoms[i]?;
            let root = self.center(atom)?;
            if atom.group > 0 {
                let owner = owners[usize::from(atom.group)].get_or_insert(root);
                if *owner != root {
                    return None;
                }
            }
            self.attach(root, atom.group == 0)?.mask |= 1 << i;
        }
        Some(())
    }

    /// Iterate the independent stars. The mandatory atoms of each star
    /// precede its optional arms, in source order. A consumer can reject
    /// the shape without compiling any dictionary constants.
    pub(crate) fn stars(
        &self,
    ) -> impl Iterator<Item = (usize, impl Iterator<Item = (&'a TriplePattern, u8)> + '_)> + '_
    {
        self.components
            .iter()
            .flatten()
            .map(|c| (c.root, c.members(&self.atoms)))
    }
}
