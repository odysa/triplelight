//! Preregistered 100M experiment. The query plan and constructor are
//! independently selectable. No process-global execution policy.
use crate::{
    adaptive::{Policy, Relation, SortPlan, Strategy, Sweep, SweepBill, SweepPlan},
    contract::{Index, Order, Size, Triple, Work},
};
use std::io;

use serde::Serialize;
use std::sync::Mutex;

const SCRATCH: usize = 16 << 20;

#[derive(Default, Serialize)]
struct Charges {
    visits: u64,
    fallback: u64,
    refused: u64,
    stripes: u64,
    heap: u64,
    peak: usize,
    controls: usize,
}

impl Charges {
    fn record(&mut self, bill: &SweepBill) {
        self.visits += 1;
        self.fallback += u64::from(bill.fallback);
        self.refused += bill.space.refused;
        self.stripes += bill.space.fallback;
        self.heap += bill.heap;
        self.peak = self.peak.max(bill.space.peak);
        self.controls = self.controls.max(bill.controls);
    }
}

pub(super) struct Anchors<const COMBINED: bool, const FIT: bool>(Relation, Option<Mutex<Charges>>);

impl<const COMBINED: bool, const FIT: bool> Anchors<COMBINED, FIT> {
    pub(super) fn trace(&self) -> serde_json::Value {
        self.1.as_ref().map_or(serde_json::Value::Null, |m| {
            serde_json::json!(std::mem::take(&mut *m.lock().unwrap()))
        })
    }
    pub(super) fn aggregate(&self, s: u64, p: Triple, w: &mut Work) -> u128 {
        self.0.aggregate(s, p, w)
    }
}
impl<const COMBINED: bool, const FIT: bool> Index for Anchors<COMBINED, FIT> {
    const NAME: &'static str = Relation::NAME;
    const METERED: bool = Relation::METERED;
    fn build(rows: &[Triple]) -> Self {
        let policy = Policy {
            strategy: Strategy::Anchors,
            ..Policy::default()
        };
        Self(
            if FIT {
                Relation::assemble(rows, policy, SortPlan::Fit)
                    .expect("one ascending SPO input window")
                    .0
            } else {
                Relation::with_policy(rows, policy, |_, _, _| 1)
            },
            None,
        )
    }
    fn size(&self) -> Size {
        self.0.size()
    }
    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.0.write(out)
    }
    fn open(image: &[u8]) -> io::Result<Self> {
        let track = std::env::var_os("TRIPLELIGHT_TRACE_DERIVED")
            .is_some_and(|v| v == "1")
            .then(Mutex::default);
        Ok(Self(Relation::open(image)?, track))
    }
    fn visit(
        &self,
        order: Order,
        prefix: &[u64],
        lo: u64,
        hi: Option<u64>,
        work: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let plan = if COMBINED {
            SweepPlan::Combined
        } else {
            SweepPlan::Current
        };
        let request = Sweep {
            order,
            prefix,
            lo,
            hi,
            plan,
        };
        let mut bill = SweepBill::new(SCRATCH);
        self.0.sweep(request, work, &mut bill, emit);
        if let Some(trace) = &self.1 {
            trace.lock().unwrap().record(&bill);
        }
    }
    fn seek(&self, order: Order, prefix: &[u64], lo: u64, w: &mut Work) -> Option<Triple> {
        self.0.seek(order, prefix, lo, w)
    }
    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        self.0.count(order, prefix, w)
    }
    fn intersect(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        w: &mut Work,
        emit: &mut dyn FnMut(u64) -> bool,
    ) {
        self.0.intersect(left, right, w, emit)
    }
    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        w: &mut Work,
    ) -> u64 {
        self.0.intersect_count(left, right, w)
    }
}
