//! Weighted, positive-length products. A matching opens the entire
//! smaller shore. Immutable first arrivals can then certify every live
//! pair using only a histogram and two representative columns.
//!
//! On an inconclusive certificate the same cursors continue. A successful
//! unmatched probe has already paid for the anchor's first discovery of
//! that row, so that discovery cannot fund a second row event.
use super::{END, Meter, Pair, Proof, Searches, Space, TermId, UNBOUND};
use crate::id_hash::IdMap;
use std::fmt::Write;

/// Borrow the producer's index. No sortedness assumption is needed beyond
/// its guarantee that every key occurs exactly once with positive mass.
#[derive(Clone, Copy)]
pub(in crate::path::crj) struct Shore<'a> {
    keys: &'a [TermId],
    mass: &'a [u64],
    rank: &'a IdMap<usize>,
}

impl<'a> Shore<'a> {
    pub(in crate::path::crj) fn new(
        keys: &'a [TermId],
        mass: &'a [u64],
        rank: &'a IdMap<usize>,
    ) -> Self {
        Self { keys, mass, rank }
    }
}

#[derive(Default)]
struct Groups {
    first: Vec<TermId>,
    frequency: IdMap<usize>,
    representatives: [Option<usize>; 2],
    live: usize,
    weight: u64,
}

impl Groups {
    fn prepare(&mut self, n: usize) -> Option<()> {
        self.first.try_reserve_exact(n).ok()?;
        self.frequency.try_reserve(n).ok()
    }

    fn add(&mut self, first: Option<TermId>, weight: u64) -> Option<()> {
        let i = self.first.len();
        self.first.push(first.unwrap_or(UNBOUND));
        if let Some(v) = first {
            let index = self.frequency.len();
            let size = self.frequency.entry(v).or_default();
            if *size == 0 && index < 2 {
                self.representatives[index] = Some(i);
            }
            *size += 1;
            self.live += 1;
            self.weight = self.weight.checked_add(weight)?;
        }
        Some(())
    }

    /// With +, only the row ID can disqualify an entire group. Thus
    /// these two representatives choose exactly the same first eligible
    /// anchor as scanning all live columns in factor order.
    fn anchor(&self, row: TermId) -> Option<usize> {
        self.representatives
            .into_iter()
            .flatten()
            .find(|&i| self.first[i] != row)
    }

    /// Partition the union r[t] = s, r[t] = f[s] and t = f[s].
    /// A self-loop at the source collapses the first two buckets.
    /// The singleton contributes only if live and outside both.
    fn incidence(&self, s: TermId, f: TermId, columns: Shore<'_>) -> [usize; 3] {
        let direct = self.frequency.get(&s).copied().unwrap_or(0);
        let meet = if f == s {
            0
        } else {
            self.frequency.get(&f).copied().unwrap_or(0)
        };
        let single = columns.rank.get(&f).is_some_and(|&i| {
            let r = self.first[i];
            r != UNBOUND && r != s && r != f
        });
        [direct, meet, usize::from(single)]
    }
}

#[derive(Default)]
struct Trial {
    matched: usize,
    probes: usize,
    reserved: usize,
    redeemed: usize,
    included: usize,
    skipped: usize,
    incidence: [u64; 3],
    prelude: Option<[u64; 2]>,
    prelude_ns: u128,
}

impl Trial {
    fn report(&self, meter: &mut Meter, reverse: bool, groups: &Groups, result: Option<[u64; 3]>) {
        let [events, edges] = self.prelude.unwrap_or_else(|| meter.contact_work());
        meter.contact_report(|s| {
            let status = match result {
                None => "refused",
                Some([_, _, 0]) => "certified",
                Some(_) => "meeting",
            };
            let bulk = result.map_or(0, |out| out[1]);
            let [direct, meet, single] = self.incidence;
            write!(s, r#","contact":"{status}","contact_transposed":{reverse},"contact_events":{events},"contact_edges":{edges},"contact_ns":{}"#, self.prelude_ns).unwrap();
            write!(s, r#","contact_matched":{},"contact_probes":{},"contact_reserved":{},"contact_redeemed":{}"#,
                   self.matched, self.probes, self.reserved, self.redeemed).unwrap();
            write!(s, r#","contact_groups":{},"contact_live_columns":{},"contact_included":{},"contact_skipped":{}"#,
                   groups.frequency.len(), groups.live, self.included, self.skipped).unwrap();
            write!(s, r#","contact_direct":{direct},"contact_meet":{meet},"contact_single":{single},"contact_bulk":{bulk}"#).unwrap();
        });
    }
}

#[derive(Clone, Copy)]
struct Pivot {
    pair: Pair,
    roots: (u32, u32),
    column: usize,
}

struct Product<'a> {
    rows: Shore<'a>,
    columns: Shore<'a>,
    reverse: bool,
    groups: Groups,
    prepaid: Vec<u32>,
    trial: Trial,
}

impl<'a> Product<'a> {
    fn orient([left, right]: [Shore<'a>; 2]) -> Self {
        let reverse = left.keys.len() < right.keys.len();
        let (rows, columns) = if reverse {
            (right, left)
        } else {
            (left, right)
        };
        Self {
            rows,
            columns,
            reverse,
            groups: Groups::default(),
            prepaid: Vec::new(),
            trial: Trial::default(),
        }
    }

    /// Keep all trace labels in physical post-sweep order, even when
    /// it is the reverse shore that supplies the unmatched rows.
    fn pair(&self, i: usize, j: usize) -> Pair {
        let row = self.rows.keys[i];
        let column = self.columns.keys[j];
        if self.reverse {
            (column, row)
        } else {
            (row, column)
        }
    }

    fn pivot(
        &self,
        walks: &mut Searches<'_>,
        i: usize,
        j: usize,
        space: &mut Space<'_>,
    ) -> Option<Pivot> {
        let pair = self.pair(i, j);
        let f = walks.forward.open(pair.0, false, space)?;
        let r = walks.reverse.open(pair.1, false, space)?;
        Some(Pivot {
            pair,
            roots: (f, r),
            column: j,
        })
    }

    fn advance(
        &self,
        walks: &mut Searches<'_>,
        pivot: Pivot,
        anchor: bool,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Option<TermId>> {
        let reverse = self.reverse ^ anchor;
        let (side, id) = if reverse {
            (&mut walks.reverse, pivot.roots.1)
        } else {
            (&mut walks.forward, pivot.roots.0)
        };
        side.step(id, walks.p?, pivot.pair, reverse, meter, space)
    }

    fn redeem(&mut self, j: usize, arrival: Option<TermId>) -> bool {
        if self.trial.reserved == self.trial.redeemed {
            return false;
        }
        let Some(i) = arrival.and_then(|v| self.rows.rank.get(&v)) else {
            return false;
        };
        let credit = &mut self.prepaid[*i];
        if *credit != j as u32 {
            return false;
        }
        *credit = END;
        self.trial.redeemed += 1;
        true
    }

    fn visible(
        &self,
        walks: &Searches<'_>,
        pivot: Pivot,
        recent: Option<[Option<TermId>; 2]>,
        space: &Space<'_>,
    ) -> Option<Proof> {
        let changed = recent.map(|[row, anchor]| {
            if self.reverse {
                [anchor, row]
            } else {
                [row, anchor]
            }
        });
        if let Some(proof) = walks.known(pivot.pair, pivot.roots, changed, &mut None, space) {
            return Some(proof);
        }
        let (f, r) = pivot.roots;
        let met = if let Some([x, y]) = changed {
            x.is_some_and(|v| walks.reverse.has(r, v)) || y.is_some_and(|v| walks.forward.has(f, v))
        } else {
            walks.forward.intersects(f, &walks.reverse, r, space)
        };
        met.then_some(Proof::Meet)
    }

    fn open(
        &mut self,
        walks: &mut Searches<'_>,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<()> {
        let n = self.columns.keys.len();
        self.groups.prepare(n)?;
        for i in 0..n {
            let pivot = self.pivot(walks, i, i, space)?;
            meter.round(space);
            self.advance(walks, pivot, false, meter, space)?;
            let first = self.advance(walks, pivot, true, meter, space)?;
            self.groups.add(first, self.columns.mass[i])?;
            self.trial.matched += 1;
        }
        if n == self.rows.keys.len() || self.groups.live == 0 {
            return Some(());
        }
        self.prepaid.try_reserve_exact(self.rows.keys.len()).ok()?;
        self.prepaid.resize(self.rows.keys.len(), END);
        for i in n..self.rows.keys.len() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let s = self.rows.keys[i];
            let Some(j) = self.groups.anchor(s) else {
                continue;
            };
            let side = walks.side(!self.reverse);
            let id = side.lookup(self.columns.keys[j])?;
            // A previous failed probe may have advanced this column.
            // Knowing one such cell says nothing about the other columns.
            if side.has(id, s) || side.exhausted(id) {
                self.trial.skipped += 1;
                continue;
            }
            let pivot = self.pivot(walks, i, j, space)?;
            meter.round(space);
            let row = self.advance(walks, pivot, false, meter, space)?;
            self.trial.probes += 1;
            if self
                .visible(walks, pivot, Some([row, None]), space)
                .is_some_and(Proof::yes)
            {
                self.prepaid[i] = j as u32;
                self.trial.reserved += 1;
            } else {
                // Even an empty row must buy a fresh partner. The final
                // end marker is never prepaid, so this loop terminates.
                loop {
                    let x = self.advance(walks, pivot, true, meter, space)?;
                    if !self.redeem(j, x) {
                        break;
                    }
                    meter.round(space);
                }
            }
        }
        Some(())
    }

    /// First arrivals remain valid even when a column advanced during
    /// the unmatched probes. An unopened row is included only if every
    /// live column's first event is already a direct proof for the row.
    fn certificate(&mut self, walks: &Searches<'_>, space: &Space<'_>) -> Option<u64> {
        let side = walks.side(self.reverse);
        let mut weight = 0u64;
        let mut complete = true;
        for (i, &s) in self.rows.keys.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let incidence = if let Some(id) = side.lookup(s) {
                let first = side.roots.get(id).first;
                if first == END {
                    continue;
                }
                self.groups
                    .incidence(s, side.seen.get(first).value, self.columns)
            } else {
                [self.groups.frequency.get(&s).copied().unwrap_or(0), 0, 0]
            };
            if incidence.iter().sum::<usize>() != self.groups.live {
                complete = false;
                continue;
            }
            for (total, count) in self.trial.incidence.iter_mut().zip(incidence) {
                *total += count as u64;
            }
            self.trial.included += 1;
            weight = weight.checked_add(self.rows.mass[i])?;
        }
        complete.then_some(weight)?.checked_mul(self.groups.weight)
    }

    fn decide(
        &mut self,
        walks: &mut Searches<'_>,
        pivot: Pivot,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<Proof> {
        let mut recent = None;
        loop {
            if let Some(proof) = self.visible(walks, pivot, recent, space) {
                return Some(proof);
            }
            meter.round(space);
            let anchor = self.advance(walks, pivot, true, meter, space)?;
            let row = if self.redeem(pivot.column, anchor) {
                None
            } else {
                self.advance(walks, pivot, false, meter, space)?
            };
            recent = Some([row, anchor]);
        }
    }

    /// Residual decisions stream in logical row order with all prefixes
    /// and outstanding reservations intact. No pair directory is built.
    fn resume(
        &mut self,
        walks: &mut Searches<'_>,
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<u64> {
        let mut sum = 0u64;
        for i in 0..self.rows.keys.len() {
            for j in 0..self.columns.keys.len() {
                if calls.is_multiple_of(4096) {
                    space.check()
                }
                let pivot = self.pivot(walks, i, j, space)?;
                meter.demand(pivot.pair);
                let proof = self.decide(walks, pivot, meter, space)?;
                meter.decide(pivot.pair, proof, space)?;
                *calls += 1;
                if proof.yes() {
                    sum = sum.checked_add(self.rows.mass[i].checked_mul(self.columns.mass[j])?)?;
                }
            }
        }
        Some(sum)
    }
}

impl Searches<'_> {
    pub(in crate::path::crj) fn contact(
        &mut self,
        axes: [Shore<'_>; 2],
        calls: &mut usize,
        meter: &mut Meter,
        space: &mut Space<'_>,
    ) -> Option<[u64; 3]> {
        let mut product = Product::orient(axes);
        let start = meter.begin();
        let accepted = product
            .open(self, meter, space)
            .map(|_| product.certificate(self, space));
        product.trial.prelude = Some(meter.contact_work());
        if let Some(t) = start {
            product.trial.prelude_ns = t.elapsed().as_nanos()
        }
        let result = accepted.and_then(|count| match count {
            Some(total) => {
                let bulk = product.rows.keys.len() as u64 * product.columns.keys.len() as u64;
                Some([total, bulk, 0])
            }
            None => {
                let total = product.resume(self, calls, meter, space)?;
                Some([total, 0, *calls as u64])
            }
        });
        product
            .trial
            .report(meter, product.reverse, &product.groups, result);
        result
    }
}
