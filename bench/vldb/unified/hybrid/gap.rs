//! Repair a lower bound in a quotient without expanding an entire prefix.
//! If the next core head is h, the only earlier legal answer must be
//! an alias in [lo,h) whose head is < lo and satisfies this prefix.
use super::{merge, Fibers, Index, Order, Triple, Work};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Gap {
    Expand,
    Aliases,
    Owners,
    Bounded,
}

impl Gap {
    pub(super) fn current() -> Self {
        match std::env::var("TL_FIBER_GAP").as_deref() {
            Ok("aliases") => Self::Aliases,
            Ok("owners") => Self::Owners,
            Ok("bounded") => Self::Bounded,
            _ => Self::Expand,
        }
    }
}

fn restore(order: Order, fixed: &[u64], mut row: Triple) -> Triple {
    for (&axis, &id) in order.iter().zip(fixed) {
        row[axis] = id;
    }
    row
}

impl<const JOINT: bool> Fibers<JOINT> {
    pub(super) fn repair(
        &self,
        order: Order,
        fixed: &[u64],
        lo: u64,
        w: &mut Work,
    ) -> Option<Triple> {
        let k = fixed.len();
        let axis = order[k];
        let d = self.directory(axis).unwrap();
        let mut key = self.prefix(order, fixed, w);
        let mut best = self.core.seek(order, &key[..k], lo, w);
        let upper = best.map(|row| row[axis]);
        let ids = d.aliases();
        let start = ids.lower(lo, w);
        let end = upper.map_or(ids.len(), |cap| ids.lower(cap, w));
        let mut range = start..end;
        // An owner in [lo,h) cannot qualify. All later members of a
        // qualifying class have exactly the same set of legal suffixes.
        let probes = match self.gap {
            Gap::Owners => 0,
            Gap::Aliases => range.len(),
            Gap::Bounded if range.len() <= 4 => range.len(),
            Gap::Bounded => range
                .len()
                .min(4 + self.core.count(order, &key[..k], w) as usize / 4),
            Gap::Expand => unreachable!(),
        };
        for i in range.by_ref().take(probes) {
            let owner = d.owner_at(i, w);
            if owner < lo {
                key[k] = owner;
                if let Some(mut row) = self.core.seek(order, &key[..k + 1], 0, w) {
                    row[axis] = ids.get(i, w);
                    return Some(restore(order, fixed, row));
                }
            }
        }
        if !range.is_empty() {
            // The first suffix is already minimal. Within an equal-owner
            // run a second suffix cannot improve the answer.
            let floor = ids.get(range.start, w);
            let mut extra = Work::default();
            let mut previous = None;
            self.core
                .visit(order, &key[..k], 0, Some(lo), w, &mut |mut row| {
                    let head = row[axis];
                    if previous == Some(head) {
                        return true;
                    }
                    previous = Some(head);
                    let members = d.span(head, floor, best.map(|v| v[axis]), &mut extra);
                    if !members.is_empty() {
                        row[axis] = d.member(members.start, &mut extra);
                        best = Some(row);
                        return row[axis] != floor;
                    }
                    true
                });
            merge(w, extra);
        }
        best.map(|row| restore(order, fixed, row))
    }
}
