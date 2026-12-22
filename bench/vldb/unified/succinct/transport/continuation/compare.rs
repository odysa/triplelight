//! Same-image ablations. No oracle state or future stop enters the plan.
use super::{Order, Plan, Purchase, Relation, Source, Trial, Triple, WindowMode, Work};
impl Relation {
    pub fn report_probe(
        &self,
        order: Order,
        prefix: &[u64],
        policy: (&str, &str, &str, usize),
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> Option<([u64; 28], [u64; 12])> {
        let (source, window, buy, scratch) = policy;
        let source = Source::parse(source)?;
        let window = match window {
            "off" => WindowMode::Off,
            "refund" => WindowMode::Refund,
            _ => return None,
        };
        let mut trial = Trial {
            policy: Purchase::parse(buy)?,
            receipt: [0; 12],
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
        Some((trace, trial.receipt))
    }
}
