//! Same-image ablations. No oracle state or future stop enters the plan.
use super::{Order, Plan, Purchase, Relation, Roles, Source, Trial, Triple, WindowMode, Work};
type Comparison = ([u64; 28], [u64; 12], [u64; 12]);
type Callback = ([u64; 28], [u64; 12], [u64; 12], [u64; 4]);
impl Relation {
    pub fn report_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<([u64; 28], [u64; 12])> {
        self.role_probe(
            order,
            prefix,
            (policy.0, policy.1, policy.2, "off", policy.3),
            w,
            emit,
        )
        .map(|(trace, bill, _)| (trace, bill))
    }
    pub fn role_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, &str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<Comparison> {
        self.callback_probe(order, prefix, policy, w, emit)
            .map(|(trace, bill, roles, _)| (trace, bill, roles))
    }
    pub fn callback_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, &str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<Callback> {
        self.remaining_probe(order, prefix, policy, w, emit)
            .map(|(parts, _)| parts)
    }

    pub fn remaining_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, &str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<(Callback, [u64; 9])> {
        let (source, window, buy, roles, scratch) = policy;
        let source = Source::parse(source)?;
        let window = match window {
            "off" => WindowMode::Off,
            "refund" => WindowMode::Refund,
            _ => return None,
        };
        let mut trial = Trial {
            policy: Purchase::parse(buy)?,
            roles: Roles::named(roles)?,
            receipt: [0; 12],
            events: [0; 4],
            range: [0; 9],
        };
        let plan = Plan {
            order,
            source,
            window,
            delay: 1,
            budget: scratch / 4,
            bounds: (0, None),
        };
        let trace = if self.bands.is_detached() {
            if source.ranked() || window != WindowMode::Refund {
                return None;
            }
            self.frontier_report(plan, prefix, w, emit, &mut trial)?
        } else {
            self.root_report(plan, prefix, w, emit, &mut trial)?
        };
        Some((
            (trace, trial.receipt, trial.roles.receipt(), trial.events),
            trial.range,
        ))
    }
}
