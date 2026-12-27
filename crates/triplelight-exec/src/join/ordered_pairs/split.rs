//! Plan and acquire both mandatory arms of a strict comparison. A plan
//! that reads just one arm must prove the separator and a bijection of
//! every variable first. The consumer sees only ranked incidences.
use super::{Comparison, Ranked, Role, bytes};
use crate::{
    Ctx, Reservation, Slot, Snapshot, TermId, TriplePattern, UNBOUND, Variable, plan_trace,
    sparql::{NamedNodePattern, TermPattern},
};

#[derive(Clone, Copy, Eq, PartialEq)]
pub(super) enum Source {
    Separate,
    Replay,
    Single,
}

pub(super) const MAX_ATOMS: usize = 32;

struct Cut {
    separator: usize,
    first: u64,
}

impl Cut {
    fn prove(atoms: &[u64], x: usize, y: usize, required: Option<usize>) -> Option<Self> {
        if !(2..=MAX_ATOMS).contains(&atoms.len()) || x >= 64 || y >= 64 || x == y {
            return None;
        }
        let bound = atoms.iter().fold(0u64, |all, &atom| all | atom);
        let a = 1u64 << x;
        let b = 1u64 << y;
        if bound & a == 0 || bound & b == 0 {
            return None;
        }
        let mut candidates = bound & !(a | b);
        // A projected COUNT(DISTINCT ?key) must refer to the chosen
        // separator. A more balanced cut through a different slot changes it.
        if let Some(index) = required {
            candidates &= 1u64.checked_shl(index.try_into().ok()?)?;
        }
        let mut best = None;
        let mut price = usize::MAX;
        while candidates != 0 {
            let separator = candidates.trailing_zeros() as usize;
            candidates &= candidates - 1;
            let key = 1u64 << separator;
            if atoms.iter().any(|atom| atom & !key == 0) {
                continue;
            }
            let flood = |mut seen: u64| {
                loop {
                    let previous = seen;
                    for &atom in atoms {
                        if atom & seen != 0 {
                            seen |= atom & !key
                        }
                    }
                    if seen == previous {
                        return seen;
                    }
                }
            };
            let first = flood(a);
            if first & b != 0 {
                continue;
            }
            let second = flood(b);
            if (first | second | key) != bound || first & second != 0 {
                continue;
            }
            let touches = |side| atoms.iter().any(|atom| atom & key != 0 && atom & side != 0);
            if !touches(first) || !touches(second) {
                continue;
            }
            let count = atoms.iter().filter(|&&m| m & first != 0).count();
            let cost = count.max(atoms.len() - count);
            if cost < price {
                price = cost;
                best = Some(Self { separator, first });
            }
        }
        best
    }
}

struct Renaming {
    forward: [u8; 64],
    backward: [u8; 64],
}

impl Renaming {
    fn assign(&mut self, a: usize, b: usize) -> bool {
        if a >= 64 || b >= 64 {
            return false;
        }
        if self.forward[a] == 64 && self.backward[b] == 64 {
            self.forward[a] = b as u8;
            self.backward[b] = a as u8;
        }
        self.forward[a] == b as u8 && self.backward[b] == a as u8
    }
}

fn term(
    a: &TermPattern,
    b: &TermPattern,
    bind: &mut impl FnMut(&Variable, &Variable) -> bool,
) -> bool {
    match (a, b) {
        (TermPattern::Variable(x), TermPattern::Variable(y)) => bind(x, y),
        (TermPattern::NamedNode(x), TermPattern::NamedNode(y)) => x == y,
        (TermPattern::Literal(x), TermPattern::Literal(y)) => x == y,
        // Keep existential blank slots and nested terms outside this proof.
        _ => false,
    }
}

/// Split has already proved that exactly one bound slot crosses the cut.
/// Match the comparison operands, fix the cut, and prove a bijection of
/// the remaining variables in the original per-arm atom order.
fn equivalent(
    first: &[TriplePattern],
    second: &[TriplePattern],
    [x, y, key]: [usize; 3],
    index: impl Fn(&Variable) -> Option<usize>,
) -> bool {
    if first.is_empty() || first.len() != second.len() || x == y || x == key || y == key {
        return false;
    }
    let mut map = Renaming {
        forward: [64; 64],
        backward: [64; 64],
    };
    if !map.assign(x, y) || !map.assign(key, key) {
        return false;
    }
    let mut bind = |a: &Variable, b: &Variable| match (index(a), index(b)) {
        (Some(i), Some(j)) => map.assign(i, j),
        _ => false,
    };
    first.iter().zip(second).all(|(a, b)| {
        let predicate = match (&a.predicate, &b.predicate) {
            (NamedNodePattern::Variable(u), NamedNodePattern::Variable(v)) => bind(u, v),
            (NamedNodePattern::NamedNode(u), NamedNodePattern::NamedNode(v)) => u == v,
            _ => false,
        };
        predicate
            && term(&a.subject, &b.subject, &mut bind)
            && term(&a.object, &b.object, &mut bind)
    })
}

struct Arm<'a> {
    roles: Vec<Role>,
    _hold: Option<Reservation<'a>>,
}

// Split and its proof are private. The one-arm execution stores no
// unverified second pattern and cannot accidentally evaluate it.
enum Right {
    Read(Vec<TriplePattern>, usize),
    Replay,
    Mirror,
}
struct Inputs {
    left: Vec<TriplePattern>,
    name: usize,
    key: usize,
    right: Right,
}

impl Inputs {
    // Recognition is independent of the snapshot evaluator. Both sides use
    // the same slot mapping, including any blank and predicate slots.
    fn plan(
        order: &Comparison<'_>,
        reverse: bool,
        required: Option<&Variable>,
        source: Source,
        slots: impl Fn(&TriplePattern) -> Option<[Slot; 3]>,
        index: impl Fn(&Variable) -> Option<usize>,
    ) -> Option<Inputs> {
        let patterns = order.patterns;
        let (a, b) = if reverse {
            (order.high, order.low)
        } else {
            (order.low, order.high)
        };
        let (x, y) = (index(a)?, index(b)?);
        let required = match required {
            Some(v) => Some(index(v)?),
            None => None,
        };
        let mut atoms = [0u64; MAX_ATOMS];
        for (atom, pat) in atoms.iter_mut().zip(patterns) {
            for slot in slots(pat)? {
                if let Slot::Var(i) = slot {
                    *atom |= 1u64.checked_shl(i.try_into().ok()?)?;
                }
            }
        }
        let split = Cut::prove(&atoms[..patterns.len()], x, y, required)?;
        let (mut first, mut second) = (Vec::new(), Vec::new());
        for (atom, pat) in atoms.iter().zip(patterns) {
            if *atom & split.first != 0 {
                first.push(pat.clone())
            } else {
                second.push(pat.clone())
            }
        }
        let key = split.separator;
        let right = match source {
            Source::Separate => Right::Read(second, y),
            Source::Single | Source::Replay => {
                if !equivalent(&first, &second, [x, y, key], index) {
                    return None;
                }
                if source == Source::Replay {
                    Right::Replay
                } else {
                    Right::Mirror
                }
            }
        };
        Some(Inputs {
            left: first,
            name: x,
            key,
            right,
        })
    }
}
impl<'a, S: Snapshot + ?Sized> Ctx<'a, S> {
    // Check both arms before materializing either. Even a known term can
    // have no matches in its required position or combination of positions.
    // Preserve the ordinary BGP's empty-input shortcut in that case.
    fn ordered_atom(&self, pattern: &TriplePattern) -> Option<[Slot; 3]> {
        let slots = self.slots(pattern);
        if slots.contains(&Slot::Const(None)) {
            return None;
        }
        let fixed = slots.map(|s| match s {
            Slot::Const(value) => value,
            Slot::Var(_) => None,
        });
        let (perm, prefix, n) = crate::bgp::choose_perm(&fixed);
        (n == 0 || self.count(perm, &prefix[..n]) != 0).then_some(slots)
    }

    fn complete_roles(
        &self,
        patterns: &[TriplePattern],
        key: usize,
        name: usize,
    ) -> Option<Arm<'a>> {
        let flat = self.eval_bgp_filtered_flat(patterns, vec![self.empty_row()], &[]);
        let _live = self.reserve(bytes::<TermId>(flat.capacity())?);
        let width = self.vars.len();
        let rows = flat.len() / width;
        u32::try_from(rows).ok()?;
        let hold = self.reserve(bytes::<Role>(rows)?);
        let mut roles = Vec::with_capacity(rows);
        for (i, row) in flat.chunks_exact(width).enumerate() {
            if i.is_multiple_of(4096) {
                self.check()
            }
            if row[key] == UNBOUND || row[name] == UNBOUND {
                return None;
            }
            roles.push((row[key], row[name]));
        }
        Some(Arm { roles, _hold: hold })
    }

    // Swapping the operands for GROUP BY high reverses the comparison
    // order as well.
    pub(super) fn ordered_inputs(
        &self,
        order: &Comparison<'_>,
        reverse: bool,
        required: Option<&Variable>,
        source: Source,
    ) -> Option<(Ranked<'a>, Option<plan_trace::Trace>)> {
        self.check();
        let inputs = Inputs::plan(
            order,
            reverse,
            required,
            source,
            |t| self.ordered_atom(t),
            |v| self.vars.get(v.as_str()).copied(),
        )?;
        let mut trace = plan_trace::enabled().then(|| plan_trace::Trace::new(order.patterns, 1));
        let left = self.complete_roles(&inputs.left, inputs.key, inputs.name)?;
        let second;
        let other: &[Role] = match inputs.right {
            Right::Read(patterns, slot) => {
                second = self.complete_roles(&patterns, inputs.key, slot)?;
                &second.roles
            }
            Right::Replay => &left.roles,
            Right::Mirror => &[],
        };
        let keys = self.ranked_roles(&left.roles, other, reverse)?;
        if let Some(t) = &mut trace {
            t.note("left_roles", left.roles.len());
            if source == Source::Separate {
                t.note("right_roles", other.len());
            } else {
                t.note("right_roles", 0);
                t.note("matched_atoms", inputs.left.len());
                t.note("role_evaluations", 1);
                t.note("reused_roles", left.roles.len());
                t.note("ranked_occurrences", keys.left.len() + keys.right.len());
            }
            t.note("terms", keys.ids.len());
        }
        Some((keys, trace))
    }
}
