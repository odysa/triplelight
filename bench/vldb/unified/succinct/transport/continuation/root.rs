//! Direct continuation over ordinary and projected unsigned images.
//! Both source orders deliver increasing consecutive PS ordinals within
//! each predicate. No terminal bitmap or whole-relation prepass.
//! The optional low-layer sweep permutes the selected packet positions.
use super::super::super::{bits::SelectMeter, SupportRanks};
#[cfg(feature = "frontier_trace")]
use super::{Order, WindowMode};
use super::{Plan, Relation, Source, Trial, Triple, Work};

#[cfg(test)]
mod tests;

impl Relation {
    /// Same-process comparison bypasses the process-wide environment
    /// cache. A refusal returns None before visiting the sink.
    #[cfg(feature = "frontier_trace")]
    pub fn prefix_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<[u64; 28]> {
        let source = Source::parse(policy.0)?;
        let window = match policy.1 {
            "off" => WindowMode::Off,
            "prepaid" => WindowMode::Prepaid,
            "refund" => WindowMode::Refund,
            _ => return None,
        };
        let plan = Plan {
            order,
            source,
            window,
            delay: 0,
            budget: policy.2 / 4,
            bounds: (0, None),
        };
        self.root_scan(plan, prefix, w, emit)
    }

    pub(super) fn root_scan(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<[u64; 28]> {
        self.root_report(plan, prefix, w, emit, &mut Trial::environment())
    }

    pub(super) fn root_report(
        &self,
        plan: Plan,
        prefix: &[u64],
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
        trial: &mut Trial,
    ) -> Option<[u64; 28]> {
        if !self.accepts(plan.order, prefix)
            || self.forest.is_some()
            || plan.source == Source::Staged
        {
            return None;
        }
        let by_subject = plan.order[0] == 0;
        let slots = if by_subject { self.domain[1].len() } else { 1 };
        let profile = if by_subject {
            SupportRanks::of(&self.subjects, &self.predicates)
        } else {
            SupportRanks::default()
        };
        let mut ledger = self.bands.root_slots(
            slots,
            self.domain[2].len(),
            trial.roles.reserve(plan.budget, w),
            plan.window,
            profile.end_bound(),
            w,
        )?;
        ledger.reporting(trial.policy);
        let start = w.read_bytes;
        let Some((first, second)) = self.scope(plan, prefix, w) else {
            let mut trace = [0; 28];
            trace[9] = w.read_bytes - start;
            trace[7] = trial.roles.heap();
            return Some(trace);
        };
        let whole = !by_subject
            && plan.source.ordinal()
            && prefix.is_empty()
            && first == (0..self.domain[1].len())
            && second == (0..self.domain[0].len());
        let mut meter =
            SelectMeter::new(plan.source.probes(), whole && plan.source == Source::Seeded);
        let mut tracked = 0;
        let role_bytes = trial.roles.heap();
        let mut send = Self::translate(emit, |j, i, w| trial.roles.get(j, &self.domain[j], i, w));
        let mut groups = 0;
        let mut objects = 0;
        if by_subject {
            let mut visit = |s: usize, p: usize, row, w: &mut Work| {
                groups += 1;
                let before = w.read_bytes;
                let more = ledger.row(p, row, |w| self.p_cut(p, first.end, w), w, &mut |o, w| {
                    send([s as u32, p as u32, o as u32], w)
                });
                objects += w.read_bytes - before;
                more
            };
            if plan.source == Source::Scalar {
                for s in first.clone() {
                    if !self.source_groups(plan.order, s, second.clone(), w, &mut visit) {
                        break;
                    }
                }
            } else if plan.source.ranked() {
                let mut cut = self.subjects.strict_cuts(w, &mut meter);
                let mut route = self.predicates.strict_route(w);
                let mut low = cut(first.start, w);
                'subjects: for s in first.clone() {
                    let high = cut(s + 1, w);
                    for g in low..high {
                        let (p, row) = route(g, w);
                        if !visit(s, p, row, w) {
                            break 'subjects;
                        }
                    }
                    low = high;
                }
            } else {
                let mut owner = self.subjects.owner_cursor(w);
                for g in self.subjects.expand(first.clone(), w) {
                    let (p, row) = self.predicates.route(g, w);
                    if !visit(owner(g, w), p, row, w) {
                        break;
                    }
                }
            }
        } else if whole {
            // The inverse walk supplies the predicate. PS coordinates
            // remain contiguous across changes in that label, so object
            // windows need only the final matrix endpoint.
            let mut back = self.predicates.strict_back(w, &mut meter);
            let mut owner = self.subjects.strict_owners(w);
            let mut previous = None;
            let end = self.subjects.len();
            ledger.ordered_end(end);
            for row in 0..end {
                let (p, g) = back(row, w);
                let s = owner(g, w);
                groups += 1;
                let before = w.read_bytes;
                let more = ledger.row(0, row, |_| end, w, &mut |o, w| {
                    send([s as u32, p as u32, o as u32], w)
                });
                if ledger.tracking() && previous != Some(p) {
                    tracked += 1;
                    previous = Some(p);
                }
                objects += w.read_bytes - before;
                if !more {
                    break;
                }
            }
        } else {
            // The primitive directory already provides a clipped PS range.
            // Both arms use that range to avoid a redundant endpoint map.
            let stream = plan.source == Source::Stream;
            let mut back = stream.then(|| self.predicates.back_cursor(0, true, w));
            let mut owner = stream.then(|| self.subjects.owner_cursor(w));
            let ranked = plan.source.ranked();
            let mut prepared = None;
            let mut strict = ranked.then(|| {
                let fixed = (!prefix.is_empty() && first.len() == 1)
                    .then(|| (self.subjects.expand(second.clone(), w), first.start));
                let (span, cursor) = self.predicates.strict_mapped(w, &mut meter, fixed);
                prepared = span;
                cursor
            });
            let mut current = ranked.then(|| self.subjects.strict_owners(w));
            let one = first.len() == 1;
            'outer: for p in first {
                let span = prepared.take().unwrap_or_else(|| {
                    self.predicates
                        .map(self.subjects.expand(second.clone(), w), p, w)
                });
                let end = span.end;
                if one {
                    ledger.ordered_end(end);
                }
                for row in span {
                    groups += 1;
                    let s = if let (Some(back), Some(owner)) = (&mut back, &mut owner) {
                        let (label, g) = back(row, w);
                        debug_assert_eq!(p, label);
                        owner(g, w)
                    } else if let (Some(back), Some(owner)) = (&mut strict, &mut current) {
                        let (label, g) = back(row, w);
                        debug_assert_eq!(p, label);
                        owner(g, w)
                    } else {
                        self.label(row, w).0
                    };
                    let before = w.read_bytes;
                    let more = ledger.row(0, row, |_| end, w, &mut |o, w| {
                        send([s as u32, p as u32, o as u32], w)
                    });
                    objects += w.read_bytes - before;
                    if !more {
                        break 'outer;
                    }
                }
                ledger.reset();
            }
        }
        trial.receipt = ledger.receipt();
        trial.events = ledger.events();
        trial.range = ledger.range();
        let mut trace = ledger.counters();
        trace[7] += role_bytes;
        trace[3..7].copy_from_slice(&meter.counters());
        if whole {
            trace[10] = 1;
            trace[11] = trace[0];
            trace[0] = tracked;
        }
        trace[8] = groups;
        trace[9] = w.read_bytes - start - objects;
        Some(trace)
    }
}
