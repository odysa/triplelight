//! An optional ordered reduction for a single hub and one witness IRI.
//! Membership is shared by every contribution from that hub. The values
//! themselves must be added one at a time, including repeated witnesses.
//! The ordinary aggregate remains the fallback if the source order is
//! unavailable or operands change type.
use super::{AggKind, AntiJoinPlan, IdMap, Num, Perm, Snapshot, TermId, expr, storage_failure};
use crate::Reservation;

const WORD: usize = u64::BITS as usize;
// A one-word plan could already replay 64 copies of every event. Bound
// the additional contributions even for the dense NOT EXISTS case.
const EXTRA_ADDITIONS: usize = 1 << 26;
const GROUP_BYTES_LIMIT: usize = 8 << 20;

type Total = (f32, i64);

fn workspace(rows: usize, groups: usize) -> Option<u64> {
    if groups == 0 || rows == 0 || groups.saturating_sub(WORD).checked_mul(rows)? > EXTRA_ADDITIONS
    {
        return None;
    }
    // The ID index and masks are dropped before allocating output pairs.
    // Allow 48 bytes per key for the 16-byte ID/index pair, hash table
    // capacity rounding and control bytes. Totals live across both phases.
    let index = groups
        .checked_mul(48)?
        .checked_add(groups.div_ceil(WORD).checked_mul(size_of::<u64>())?)?;
    let output = groups.checked_mul(size_of::<(TermId, Num)>())?;
    let group_bytes = groups
        .checked_mul(size_of::<Total>())?
        .checked_add(index.max(output))?;
    if group_bytes > GROUP_BYTES_LIMIT {
        return None;
    }
    let per_event = size_of::<Event>() + 2 * size_of::<(TermId, u64)>();
    u64::try_from(
        rows.checked_mul(per_event)?
            .checked_add(group_bytes.max(4096))?,
    )
    .ok()
}

struct Event {
    source: [u64; 2],
    hub: TermId,
    amount: f32,
}

pub(super) struct Ordered<'a> {
    witness: usize,
    events: Vec<Event>,
    bound: f64,
    _held: Option<Reservation<'a>>,
}

impl<'a> Ordered<'a> {
    pub(super) fn new(
        witness: usize,
        rows: usize,
        groups: usize,
        budget: Option<&'a crate::MemoryBudget>,
    ) -> Option<Self> {
        let cost = workspace(rows, groups)?;
        let held = budget.map(|b| b.try_charge(cost)).transpose().ok()?;
        Some(Self {
            witness,
            events: Vec::with_capacity(rows),
            bound: 0.0,
            _held: held,
        })
    }

    pub(super) fn push(&mut self, hub: TermId, row: &[TermId], value: Option<Num>) -> bool {
        let Some(Num::Flt(x)) = value else {
            return false;
        };
        let amount = x as f32;
        if !amount.is_finite() {
            return false;
        }
        self.bound += if amount.fract() == 0.0 {
            x.abs()
        } else {
            f64::INFINITY
        };
        self.events.push(Event {
            source: [hub.0, row[self.witness].0],
            hub,
            amount,
        });
        true
    }

    // The caller retains the workspace reservation while consuming the
    // result pairs and materializing the answer rows.
    pub(super) fn finish<S: Snapshot + ?Sized>(
        &mut self,
        snap: &S,
        check: impl Fn(),
        plan: &AntiJoinPlan<'_>,
        pred: Option<TermId>,
        groups: &[TermId],
    ) -> Option<Vec<(TermId, Num)>> {
        // A subset of integral terms whose total absolute value fits the
        // exact integer range of binary32 is invariant under regrouping.
        if self.bound <= (1u64 << 24) as f64 && self.events.len() <= 1 << 24 {
            return None;
        }
        let mut terms = Vec::with_capacity(2 * self.events.len());
        for event in &self.events {
            terms.extend(event.source.map(|id| (TermId(id), 0)));
        }
        terms.sort_unstable();
        terms.dedup();
        snap.iri_source_order(&mut terms)
            .unwrap_or_else(|e| storage_failure(e))?;
        for (i, event) in self.events.iter_mut().enumerate() {
            if i.is_multiple_of(4096) {
                check();
            }
            for id in &mut event.source {
                *id = terms[terms.binary_search_by_key(&TermId(*id), |t| t.0).ok()?].1;
            }
        }
        // Every rank must denote one IRI. A malformed source directory
        // must not allow a hub's membership to stand in for another hub.
        terms.sort_unstable_by_key(|t| t.1);
        if terms.windows(2).any(|t| t[0].1 == t[1].1) {
            return None;
        }
        drop(terms);
        self.events.sort_unstable_by_key(|e| e.source);
        // Multiple bindings at the same witness are safe only for identical
        // contributions. Physical BGP order can change across compaction.
        if self.events.windows(2).any(|pair| {
            pair[0].source == pair[1].source && pair[0].amount.to_bits() != pair[1].amount.to_bits()
        }) {
            return None;
        }

        // A hub-major probe returns all groups for a hub in a single scan.
        // Resolve membership before proceeding to the next hub. No excluded
        // list is ever merged against a differently ordered list of keys.
        let reverse = match plan.perm {
            Perm::Pos => Perm::Pso,
            Perm::Pso => Perm::Pos,
            _ => return None,
        };
        let mut probe = snap.probe(reverse);
        let mut work = 0usize;
        let mut poll = |units: usize| {
            work += units;
            if work >= 4096 {
                check();
                work = 0;
            }
        };
        let positions: IdMap<usize> = groups
            .iter()
            .copied()
            .enumerate()
            .map(|(i, id)| {
                poll(1);
                (id, i)
            })
            .collect();
        let mut membership = vec![0u64; groups.len().div_ceil(WORD)];
        let mut totals: Vec<Total> = vec![(0.0, 0); groups.len()];
        for block in self.events.chunk_by(|a, b| a.source[0] == b.source[0]) {
            check();
            membership.fill(0);
            if let Some(p) = pred {
                super::super::visit(probe.as_mut(), &[p, block[0].hub], |g| {
                    poll(1);
                    if let Some(&i) = positions.get(&g) {
                        membership[i / WORD] |= 1u64 << (i % WORD);
                    }
                });
            }
            // Probe each hub once, even if its groups span many words.
            // Complement only valid positions of a partial final word.
            for (chunk, &matched) in totals.chunks_mut(WORD).zip(&membership) {
                let mut mask = if plan.negated {
                    !matched & (u64::MAX >> (WORD - chunk.len()))
                } else {
                    matched
                };
                while mask != 0 {
                    let (sum, count) = &mut chunk[mask.trailing_zeros() as usize];
                    mask &= mask - 1;
                    *count += block.len() as i64;
                    for batch in block.chunks(4096) {
                        poll(batch.len());
                        for event in batch {
                            *sum += event.amount;
                        }
                    }
                }
            }
        }
        drop(positions);
        drop(membership);
        self.events = Vec::new();
        let mut rows = Vec::with_capacity(groups.len());
        for (&group, (value, count)) in groups.iter().zip(totals) {
            poll(1);
            if count == 0 {
                continue;
            }
            let sum = Num::Flt(f64::from(value));
            let n = match plan.kind {
                AggKind::Sum => sum,
                AggKind::Avg => expr::num_op('/', sum, Num::Int(count))?,
                _ => return None,
            };
            rows.push((group, n));
        }
        Some(rows)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::MemoryBudget;

    #[test]
    fn wide_replay_declines_excess_work_or_space_before_allocating() {
        // Price the worst case without constructing an oversized fixture.
        assert!(workspace(EXTRA_ADDITIONS / WORD, 2 * WORD).is_some());
        assert!(workspace(EXTRA_ADDITIONS / WORD + 1, 2 * WORD).is_none());
        assert!(workspace(usize::MAX, WORD + 2).is_none());
        assert!(workspace(usize::MAX, WORD).is_none());
        assert!(Ordered::new(0, 1, GROUP_BYTES_LIMIT, None).is_none());

        let need = workspace(4, WORD + 1).unwrap();
        let small = MemoryBudget::new(need - 1);
        assert!(Ordered::new(0, 4, WORD + 1, Some(&small)).is_none());
        assert_eq!(small.used(), 0);
        let exact = MemoryBudget::new(need);
        let ordered = Ordered::new(0, 4, WORD + 1, Some(&exact)).unwrap();
        assert_eq!(exact.used(), need);
        drop(ordered);
        assert_eq!(exact.used(), 0);
    }
}
