//! Direct continuation over ordinary and projected unsigned images.
//! Both source orders deliver increasing consecutive PS ordinals within
//! each predicate. No sort, terminal bitmap or whole-relation prepass.
use super::super::super::SupportRanks;
#[cfg(feature = "frontier_trace")]
use super::{Order, WindowMode};
use super::{Plan, Relation, Source, Triple, Work};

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
        let source = match policy.0 {
            "scalar" => Source::Scalar,
            "stream" => Source::Stream,
            "rank" => Source::Rank,
            _ => return None,
        };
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
            plan.budget,
            plan.window,
            profile.end_bound(),
            w,
        )?;
        let start = w.read_bytes;
        let Some((first, second)) = self.scope(plan, prefix, w) else {
            let mut trace = [0; 28];
            trace[9] = w.read_bytes - start;
            return Some(trace);
        };
        let mut send = self.translator(None, emit);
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
            } else if plan.source == Source::Rank {
                let mut cut = self.subjects.strict_cuts(w);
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
        } else {
            // The primitive directory already provides a clipped PS range.
            // Both arms use that range to avoid a redundant endpoint map.
            let stream = plan.source == Source::Stream;
            let mut back = stream.then(|| self.predicates.back_cursor(0, true, w));
            let mut owner = stream.then(|| self.subjects.owner_cursor(w));
            let ranked = plan.source == Source::Rank;
            let mut strict = ranked.then(|| self.predicates.strict_back(w));
            let mut current = ranked.then(|| self.subjects.strict_owners(w));
            'outer: for p in first {
                let span = self
                    .predicates
                    .map(self.subjects.expand(second.clone(), w), p, w);
                let end = span.end;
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
        let mut trace = ledger.counters();
        trace[8] = groups;
        trace[9] = w.read_bytes - start - objects;
        Some(trace)
    }
}
