//! A bag of short fixed paths can be cheaper to invert completely.
//! Represent each selected subject once per witness, then probe only
//! those subjects and restore the original unfiltered BGP nesting.
use super::plan::Test;
use super::{
    Diagnostics, Edges, PathBuffer, Perm, Plan, Row, Scope, Slot, Snapshot, TermId, UNBOUND,
    storage_failure,
};
use crate::storage::StorageError;

type Pattern = [Slot; 3];

struct Axis {
    key: usize,
    rest: usize,
    predicate: TermId,
}

impl Axis {
    fn read(pat: Pattern, key: usize) -> Option<Self> {
        let [Slot::Var(s), Slot::Const(Some(predicate)), Slot::Var(rest)] = pat else {
            return None;
        };
        (key == s && s != rest).then_some(Self {
            key,
            rest,
            predicate,
        })
    }
}

struct Other {
    slot: usize,
    perm: Perm,
    prefix: [TermId; 2],
}

impl Other {
    fn read(pat: Pattern, axis: &Axis) -> Option<Self> {
        let [s, Slot::Const(Some(p)), o] = pat else {
            return None;
        };
        let (slot, perm, x) = match (s, o) {
            (Slot::Const(Some(x)), Slot::Var(slot)) => (slot, Perm::Pso, x),
            (Slot::Var(slot), Slot::Const(Some(x))) => (slot, Perm::Pos, x),
            _ => return None,
        };
        (slot != axis.key && slot != axis.rest).then_some(Self {
            slot,
            perm,
            prefix: [p, x],
        })
    }
}

fn preimage<'a, S: Snapshot + ?Sized>(
    scope: &Scope<'a, S>,
    plan: &Plan,
    target: TermId,
    cap: usize,
) -> Option<PathBuffer<'a, TermId>> {
    let mut final_link = Edges::new(scope.graph);
    let mut first = Edges::new(scope.graph);
    let mut ids = scope.list(size_of::<TermId>() as u64);
    let mut steps = 0usize;
    for (prefix, end) in plan.terms() {
        let Test::Edge(link) = end else { return None };
        for y in final_link.incoming(link, target) {
            if steps == cap {
                return None;
            }
            if steps.is_multiple_of(128) {
                scope.check()
            }
            steps += 1;
            if let Some(prefix) = prefix {
                for x in first.incoming(prefix, y) {
                    if ids.len() == cap {
                        return None;
                    }
                    if ids.len().is_multiple_of(128) {
                        scope.check()
                    }
                    ids.stage(|| x)?;
                }
            } else {
                if ids.len() == cap {
                    return None;
                }
                ids.stage(|| y)?;
            }
        }
    }
    // Sorting groups equal subjects without removing any witnesses.
    let mut n = 0usize;
    ids.values.sort_unstable_by(|a, b| {
        if n.is_multiple_of(4096) {
            scope.check()
        }
        n += 1;
        a.cmp(b)
    });
    Some(ids)
}

#[derive(Clone, Copy)]
struct Hit {
    x: TermId,
    y: TermId,
    weight: usize,
}

pub(super) fn rows<S: Snapshot + ?Sized>(
    scope: &Scope<'_, S>,
    plan: &Plan,
    target: TermId,
    key: usize,
    patterns: &[Pattern],
    input: &Row,
    trace: &mut Option<Diagnostics>,
) -> Option<Vec<Row>> {
    let (axis, second, other) = match patterns {
        [pat] => (Axis::read(*pat, key)?, false, None),
        [a, b] => {
            let (axis, second, other) = match Axis::read(*a, key) {
                Some(axis) => (axis, false, *b),
                None => (Axis::read(*b, key)?, true, *a),
            };
            let other = Other::read(other, &axis)?;
            (axis, second, Some(other))
        }
        _ => return None,
    };
    if !plan.terms().all(|(_, end)| matches!(end, Test::Edge(_))) {
        return None;
    }
    let count = |perm, prefix: &[TermId]| {
        scope
            .graph
            .count(perm, prefix)
            .unwrap_or_else(|e| storage_failure(e))
    };
    let total = count(Perm::Pso, &[axis.predicate]);
    let mut cap = (total / 32).min(1 << 17);
    if let Some(b) = scope.budget {
        cap = cap.min(b.available() / 192);
    }
    if cap < 4 {
        return None;
    }
    let ids = preimage(scope, plan, target, cap as usize)?;
    let mut hits = scope.list(size_of::<Hit>() as u64);
    let mut edge = scope.graph.probe(Perm::Pso);
    let mut mass = 0usize;
    let mut sources = 0usize;
    for group in ids.chunk_by(|x, y| x == y) {
        scope.check();
        sources += 1;
        let x = group[0];
        let prefix = [axis.predicate, x];
        let mut next = TermId(1);
        while let Some(y) = edge
            .seek(&prefix, next)
            .unwrap_or_else(|e| storage_failure(e))
        {
            if y < next {
                storage_failure(StorageError::other("nonmonotone selected posting"))
            }
            if hits.len() == (1 << 18) {
                return None;
            }
            if hits.len().is_multiple_of(128) {
                scope.check()
            }
            hits.stage(|| Hit {
                x,
                y,
                weight: group.len(),
            })?;
            mass = mass.checked_add(group.len())?;
            let Some(id) = y.0.checked_add(1) else { break };
            next = TermId(id);
        }
    }
    let witness_count = ids.len();
    drop(ids);
    let mut values = scope.list(size_of::<TermId>() as u64);
    let side = if let Some(a) = &other {
        count(a.perm, &a.prefix)
    } else {
        1
    };
    let size = mass.checked_mul(usize::try_from(side).ok()?)?;
    if size > 1 << 18 {
        return None;
    }
    // Original first choice, including the original pattern order on
    // equal floating estimates. No actual sample affects the final pick.
    let side_first = other.is_some()
        && ((side as f64) < (total as f64) || ((side as f64) == (total as f64) && second));
    if let Some(a) = &other
        && size != 0
    {
        values.stage_capacity(side as usize)?;
        let mut probe = scope.graph.probe(a.perm);
        probe
            .visit(&a.prefix, &mut |id| {
                if values.len().is_multiple_of(128) {
                    scope.check()
                }
                if values.len() == side as usize {
                    storage_failure(StorageError::other("oversized companion posting"))
                }
                values.values.push(id);
            })
            .unwrap_or_else(|e| storage_failure(e));
        if values.len() != side as usize {
            storage_failure(StorageError::other("short companion posting"))
        }
    }
    let mut out = scope.list((size_of::<Row>() + std::mem::size_of_val(input.as_slice())) as u64);
    out.stage_capacity(size)?;
    let mut emit = |hit: Hit, id: TermId| {
        for _ in 0..hit.weight {
            if out.len().is_multiple_of(4096) {
                scope.check()
            }
            let mut row = input.clone();
            row[axis.key] = hit.x;
            row[axis.rest] = hit.y;
            if let Some(a) = &other {
                row[a.slot] = id;
            }
            out.values.push(row);
        }
    };
    if other.is_none() {
        for &hit in hits.iter() {
            emit(hit, UNBOUND)
        }
    } else if side_first {
        for &id in values.iter() {
            for &hit in hits.iter() {
                emit(hit, id)
            }
        }
    } else {
        for &hit in hits.iter() {
            for &id in values.iter() {
                emit(hit, id)
            }
        }
    }
    scope.check();
    if let Some(tr) = trace {
        tr.note("branches", plan.terms().len());
        tr.note("preimage", witness_count);
        tr.note("source_keys", sources);
        tr.note("survivors", hits.len());
        tr.note("side", side);
        tr.note("side_first", side_first);
    }
    Some(out.values)
}
