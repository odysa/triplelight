//! A pair of independent optional leaves can be evaluated as two sorted
//! posting lists at the bound center. Either both contribute, or the
//! original mapping survives once. Never emit a partial match.
use super::{Ctx, ExpansionBudget, Perm, Row, Slot, Snapshot, TermId, UNBOUND, storage_failure};
use crate::sparql::TriplePattern;
use crate::storage::Probe;

#[derive(Clone, Copy)]
struct Arm {
    perm: Perm,
    predicate: TermId,
    output: usize,
}

impl Arm {
    fn new(pattern: &[Slot; 3], center: usize) -> Option<Self> {
        let [Slot::Var(s), Slot::Const(Some(p)), Slot::Var(o)] = *pattern else {
            return None;
        };
        let (perm, output) = if s == center {
            (Perm::Pso, o)
        } else if o == center {
            (Perm::Pos, s)
        } else {
            return None;
        };
        (output != center).then_some(Self {
            perm,
            predicate: p,
            output,
        })
    }
}

struct Tail<'a> {
    arm: Arm,
    probe: Box<dyn Probe + 'a>,
}

impl Tail<'_> {
    fn degree(&mut self, key: TermId) -> u64 {
        self.probe
            .count(&[self.arm.predicate, key])
            .unwrap_or_else(|e| storage_failure(e))
    }

    fn visit(&mut self, key: TermId, mut add: impl FnMut(TermId)) {
        self.probe
            .visit(&[self.arm.predicate, key], &mut add)
            .unwrap_or_else(|e| storage_failure(e))
    }
}

impl<S: Snapshot + ?Sized> Ctx<'_, S> {
    /// A fully identified conjunction over a set has zero or one match.
    /// There is no observable difference between those two cases here.
    pub(super) fn optional_conjunction(
        &self,
        rows: Vec<Row>,
        patterns: &[TriplePattern],
    ) -> Result<Vec<Row>, (Vec<Row>, Vec<usize>)> {
        let mut columns = Vec::new();
        let mut pair = [[Slot::Const(None); 3]; 2];
        for (i, pattern) in patterns.iter().enumerate() {
            self.check();
            let slots = self.slots(pattern);
            for slot in slots {
                match slot {
                    Slot::Const(None) => return Ok(rows),
                    Slot::Var(v) => columns.push(v),
                    _ => {}
                }
            }
            if i < 2 {
                pair[i] = slots
            }
        }
        columns.sort_unstable();
        columns.dedup();
        if rows.iter().enumerate().all(|(i, r)| {
            if i.is_multiple_of(4096) {
                self.check()
            }
            columns.iter().all(|&v| r[v] != UNBOUND)
        }) {
            return Ok(rows);
        }
        if patterns.len() != 2 || columns.len() != 3 {
            return Err((rows, columns));
        }
        for &key in &columns {
            let (Some(a), Some(b)) = (Arm::new(&pair[0], key), Arm::new(&pair[1], key)) else {
                continue;
            };
            // Each arm owns one different, empty slot. With sorted keys,
            // a miss can skip an entire gap in the sparser predicate.
            let mut previous = UNBOUND;
            for (i, row) in rows.iter().enumerate() {
                if i.is_multiple_of(4096) {
                    self.check()
                }
                if row[key] == UNBOUND
                    || row[key] < previous
                    || row[a.output] != UNBOUND
                    || row[b.output] != UNBOUND
                {
                    return Err((rows, columns));
                }
                previous = row[key];
            }
            return Ok(self.optional_star(rows, key, a, b));
        }
        Err((rows, columns))
    }

    fn optional_star(&self, rows: Vec<Row>, key: usize, a: Arm, b: Arm) -> Vec<Row> {
        let size_a = self.count(a.perm, &[a.predicate]);
        let size_b = self.count(b.perm, &[b.predicate]);
        if size_a == 0 || size_b == 0 {
            return rows;
        }
        let (mut budget, mut out) = ExpansionBudget::allocate(&rows, self.row_bytes(), self.budget);
        let mut left = Tail {
            arm: a,
            probe: on_data!(self, |g| g.probe(a.perm)),
        };
        let mut right = Tail {
            arm: b,
            probe: on_data!(self, |g| g.probe(b.perm)),
        };
        let mut next = Some(UNBOUND);
        let mut previous = UNBOUND;
        let mut range = 0..0;
        let mut order = self.optional_arm_order();
        for (i, row) in rows.into_iter().enumerate() {
            if i.is_multiple_of(4096) {
                self.check()
            }
            let value = row[key];
            let start = out.len();
            out.push(row);
            if previous == value {
                for (j, source) in range.clone().enumerate() {
                    if j != 0 {
                        if j.is_multiple_of(4096) {
                            self.check()
                        }
                        budget.extra(&mut out, 1);
                        out.push(out[start].clone());
                    }
                    out[start + j][a.output] = out[source][a.output];
                    out[start + j][b.output] = out[source][b.output];
                }
                continue;
            }
            previous = value;
            range = start..start;
            if next.is_some_and(|id| id < value) {
                let sparse = if size_a <= size_b {
                    &mut left
                } else {
                    &mut right
                };
                next = sparse
                    .probe
                    .seek(&[sparse.arm.predicate], value)
                    .unwrap_or_else(|e| storage_failure(e));
            }
            if next != Some(value) {
                continue;
            }
            let n = left.degree(value);
            if n == 0 {
                continue;
            }
            let m = right.degree(value);
            if m == 0 {
                continue;
            }
            // The greedy plan selects the smaller degree, retaining pattern
            // order on ties. Both tails are read once. The first output
            // stripe supplies the inner tail for all remaining outer hits.
            let (outer, inner) = if n <= m {
                (&mut left, &mut right)
            } else {
                (&mut right, &mut left)
            };
            let (x, y) = (outer.arm.output, inner.arm.output);
            let mut end = start;
            outer.visit(value, |first| {
                if end == start {
                    let mut pos = start;
                    inner.visit(value, |second| {
                        if pos != start {
                            if pos.is_multiple_of(4096) {
                                self.check()
                            }
                            budget.extra(&mut out, 1);
                            out.push(out[start].clone());
                        }
                        out[pos][x] = first;
                        out[pos][y] = second;
                        pos += 1;
                    });
                    end = pos;
                    // Order an object tail once, before copying it into
                    // the remaining stripes of this mapping.
                    if inner.arm.perm == Perm::Pso {
                        order(y, &mut out[start..end], 1);
                    }
                } else {
                    budget.extra(&mut out, end - start);
                    for pos in start..end {
                        if out.len().is_multiple_of(4096) {
                            self.check()
                        }
                        let mut binding = out[pos].clone();
                        binding[x] = first;
                        out.push(binding);
                    }
                }
            });
            // Every outer hit owns exactly the same inner sequence.
            // Finish this mapping before any duplicate key replays it.
            if outer.arm.perm == Perm::Pso {
                order(x, &mut out[start..], end - start);
            }
            range = start..out.len();
        }
        self.check();
        out
    }
}
