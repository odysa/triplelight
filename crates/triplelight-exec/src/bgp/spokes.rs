//! Conditional degree samples for competing edges on a bound center.
//! An optional semijoin can remove doomed rows before a large expansion.
use super::{
    Bgp, CHECK_ROWS, HashSet, PROBE_ROWS, Perm, Slot, Snapshot, TermId, Trace, storage_failure,
};

const SAMPLES: usize = 16;
const MAX_SPOKES: usize = 8;

struct Spoke {
    position: usize,
    predicate: TermId,
    perm: Perm,
    degrees: [u64; SAMPLES],
}

impl<S: Snapshot + ?Sized> Bgp<'_, S> {
    /// Return an index in `remaining`. All connected choices must extend the
    /// same bound key to a new variable, in either direction.
    pub(super) fn choose_spoke(
        &self,
        patterns: &[[Slot; 3]],
        remaining: &[usize],
        bound: &HashSet<usize>,
        rows: &mut Vec<TermId>,
        mut trace: Option<&mut Trace>,
    ) -> Option<usize> {
        let n = rows.len() / self.w;
        if n < 2 * SAMPLES * PROBE_ROWS as usize || remaining.len() < 2 {
            return None;
        }
        let mut center = None;
        let mut spokes = Vec::new();
        for (position, &pi) in remaining.iter().enumerate() {
            let pat = patterns[pi];
            if !pat
                .iter()
                .any(|s| matches!(s, Slot::Var(v) if bound.contains(v)))
            {
                continue;
            }
            let [Slot::Var(s), Slot::Const(Some(predicate)), Slot::Var(o)] = pat else {
                return None;
            };
            let (key, perm) = match (bound.contains(&s), bound.contains(&o)) {
                (true, false) => (s, Perm::Pso),
                (false, true) => (o, Perm::Pos),
                _ => return None,
            };
            if center.is_some_and(|v| v != key) || spokes.len() >= MAX_SPOKES {
                return None;
            }
            center = Some(key);
            spokes.push(Spoke {
                position,
                predicate,
                perm,
                degrees: [0; SAMPLES],
            });
        }
        // Charge each sample lookup as a probe. Keep the combined cost
        // below the estimated price of one scan of the current input.
        if spokes.len() < 2 || spokes.len() * SAMPLES * PROBE_ROWS as usize > n {
            return None;
        }
        let key = center?;
        let stride = n / SAMPLES;
        // Use the same stratified sample for every predicate so the
        // estimates include correlations and repeated bindings.
        for edge in &mut spokes {
            self.check();
            let mut probe = self.snap.probe(edge.perm);
            for (i, degree) in edge.degrees.iter_mut().enumerate() {
                let value = rows[(i * stride + stride / 2) * self.w + key];
                *degree = probe
                    .count(&[edge.predicate, value])
                    .unwrap_or_else(|e| storage_failure(e));
            }
        }
        let (winner, guard) = choose(&spokes);
        if let Some(guard) = guard {
            // A sample affects only the plan. Verify every omitted row by
            // an exact probe. Leave the guard in the join to bind its leaf
            // and account for its full multiplicity on surviving rows.
            let mut probe = self.snap.probe(guard.perm);
            let mut write = 0;
            for i in 0..n {
                if i.is_multiple_of(CHECK_ROWS) {
                    self.check();
                }
                let at = i * self.w;
                if probe
                    .count(&[guard.predicate, rows[at + key]])
                    .unwrap_or_else(|e| storage_failure(e))
                    == 0
                {
                    continue;
                }
                if at != write {
                    rows.copy_within(at..at + self.w, write);
                }
                write += self.w;
            }
            rows.truncate(write);
            if let Some(trace) = &mut trace {
                trace.note("semijoin", remaining[guard.position]);
                trace.note("pruned", n - write / self.w);
            }
        }
        Some(winner.position)
    }
}

/// Compare the number of rows likely to need another probe after expansion.
/// A semijoin costs one extra existence probe per input. Charge it in full,
/// even though the expansion itself then probes only the surviving rows.
fn choose(edges: &[Spoke]) -> (&Spoke, Option<&Spoke>) {
    let mut winner = &edges[0];
    let mut guard = None;
    let mut cost = u128::MAX;
    for edge in edges {
        let raw: u128 = edge.degrees.iter().map(|&n| u128::from(n)).sum();
        if raw < cost {
            cost = raw;
            winner = edge;
        }
    }
    if cost > SAMPLES as u128 {
        for edge in edges {
            for other in edges {
                if edge.position == other.position {
                    continue;
                }
                let guarded = SAMPLES as u128
                    + edge
                        .degrees
                        .iter()
                        .zip(other.degrees)
                        .filter(|(_, n)| *n != 0)
                        .map(|(&n, _)| u128::from(n))
                        .sum::<u128>();
                if guarded < cost {
                    cost = guarded;
                    winner = edge;
                    guard = Some(other);
                }
            }
        }
    }
    (winner, guard)
}
