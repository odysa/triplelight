//! A bounded secondary option for the succinct trial. Both POS and OPS
//! spellings share the same subject residuals. Other orders and specialized
//! joins remain on D unless both subject lists support the opt-in meet.
//! No persistent extra bytes when all candidates fail.
mod admit;
mod image;
mod posting;
#[cfg(test)]
mod tests;

use crate::contract::{Index, Order, Size, Triple, Work};
use crate::operations::Posting as Tail;
use crate::succinct::Relation;
use image::FRAME;
use posting::Posting;
use serde::Serialize;
use serde_json::{json, Value};
use std::io;
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Mutex,
};

// The format byte is part of the wire magic. Compile out the other
// formats in each arm, including their per-block statistics.
pub(super) const PACKED: u8 = b'P';
pub(super) const NIBBLE: u8 = b'N';
pub(super) const WIDE: u8 = b'W';
pub(super) const STRIDE: u8 = b'S';

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid reverse-list image")
}

fn is_zero(n: &u64) -> bool {
    *n == 0
}

#[derive(Default, Serialize)]
struct Meter {
    lookups: u64,
    comparisons: u64,
    hits: u64,
    fence_probes: u64,
    block_headers: u64,
    opened_blocks: u64,
    #[serde(skip_serializing_if = "is_zero")]
    residual_probes: u64,
}

pub(super) type Single = Accelerated<PACKED, false, false, true>;
pub(super) type Tiered<const JOIN: bool> = Accelerated<PACKED, true, JOIN>;

pub(super) struct Accelerated<
    const MODE: u8,
    const REFINE: bool = false,
    const JOIN: bool = false,
    const SINGLE: bool = false,
> {
    base: Relation,
    lists: Vec<Posting<MODE>>,
    // Combine once per call, never inside a sink or per decoded subject.
    meter: Mutex<Meter>,
    // Record the enlarged static directory once per proof process,
    // outside the measured operation. Timing never invokes trace().
    directory_sent: AtomicBool,
}

impl<const MODE: u8, const REFINE: bool, const JOIN: bool, const SINGLE: bool>
    Accelerated<MODE, REFINE, JOIN, SINGLE>
{
    fn new(base: Relation, lists: Vec<Posting<MODE>>) -> Self {
        Self {
            base,
            lists,
            meter: Mutex::default(),
            directory_sent: AtomicBool::new(false),
        }
    }

    fn lookup(&self, order: Order, prefix: &[u64], w: &mut Work) -> Option<&Posting<MODE>> {
        if self.lists.is_empty() {
            return None;
        }
        let key = match (order, prefix) {
            ([2, 1, 0], &[o, p]) | ([1, 2, 0], &[p, o]) => [p, o],
            _ => return None,
        };
        let mut probes = 0;
        let found = self.lists.binary_search_by_key(&key, |list| {
            probes += 1;
            list.key()
        });
        w.read_bytes += 16 * probes;
        let mut total = self.meter.lock().unwrap();
        total.lookups += 1;
        total.comparisons += probes;
        total.hits += u64::from(found.is_ok());
        found.ok().map(|i| &self.lists[i])
    }

    fn scan(
        &self,
        list: &Posting<MODE>,
        lo: u64,
        hi: Option<u64>,
        w: &mut Work,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) {
        let mut meter = Meter::default();
        list.visit(lo, hi, w, &mut meter, emit);
        self.record(meter);
    }

    fn meet(
        &self,
        a: Tail,
        b: Tail,
        w: &mut Work,
        sink: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> Option<u64> {
        if !JOIN || a.0[2] != 0 || b.0[2] != 0 {
            return None;
        }
        // Logical reads spent on a failed second lookup remain charged.
        let left = self.lookup(a.0, &a.1, w)?;
        let right = self.lookup(b.0, &b.1, w)?;
        let mut meter = Meter::default();
        let count = left.meet(right, w, &mut meter, sink);
        self.record(meter);
        Some(count)
    }

    fn record(&self, meter: Meter) {
        let mut total = self.meter.lock().unwrap();
        total.fence_probes += meter.fence_probes;
        total.block_headers += meter.block_headers;
        total.opened_blocks += meter.opened_blocks;
        total.residual_probes += meter.residual_probes;
    }

    pub(super) fn trace(&self) -> Value {
        let usage = std::mem::take(&mut *self.meter.lock().unwrap());
        if REFINE && self.directory_sent.swap(true, Ordering::Relaxed) {
            return json!({"reverse":usage});
        }
        let lists: Vec<_> = self
            .lists
            .iter()
            .map(|list| {
                json!({
                    "po":list.key(), "subjects":list.rows(), "bytes":list.bytes(),
                    "probe_rows":admit::PROBE,"probe_read_bytes":list.sample_cost(),
                })
            })
            .collect();
        json!({"reverse":usage,"lists":lists})
    }
}

impl<const MODE: u8, const REFINE: bool, const JOIN: bool, const SINGLE: bool> Index
    for Accelerated<MODE, REFINE, JOIN, SINGLE>
{
    const NAME: &'static str = match MODE {
        PACKED if SINGLE => "D-single",
        PACKED if REFINE && JOIN => "D-tier-meet",
        PACKED if REFINE => "D-tier",
        PACKED => "D-lists",
        NIBBLE => "D-nibble",
        WIDE => "D-lists-wide",
        STRIDE => "D-lists-stride",
        _ => panic!("unknown reverse posting format"),
    };
    const METERED: bool = true;

    fn build(input: &[Triple]) -> Self {
        let base = Relation::build(input);
        let s = base.size();
        let limit = (s.payload + s.navigation + s.framing + s.replicas) / 25;
        let lists = if SINGLE {
            admit::single::<MODE>(&base, input, limit as usize)
        } else if REFINE {
            admit::refine::<MODE>(&base, input, limit as usize)
        } else {
            admit::choose::<MODE>(&base, input, limit as usize)
        };
        Self::new(base, lists)
    }

    fn size(&self) -> Size {
        let mut size = self.base.size();
        if !self.lists.is_empty() {
            size.framing += FRAME as u64;
            size.replicas += self.lists.iter().map(|x| x.bytes() as u64).sum::<u64>();
        }
        size
    }

    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        image::write(&self.base, &self.lists, out)
    }

    fn open(bytes: &[u8]) -> io::Result<Self> {
        let (base, lists) = image::open(bytes)?;
        if SINGLE && lists.len() > 1 {
            return Err(invalid());
        }
        Ok(Self::new(base, lists))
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
        if let Some(list) = self.lookup(order, prefix, work) {
            self.scan(list, lo, hi, work, emit);
        } else {
            self.base.visit(order, prefix, lo, hi, work, emit);
        }
    }

    fn seek(&self, order: Order, prefix: &[u64], lo: u64, w: &mut Work) -> Option<Triple> {
        let Some(list) = self.lookup(order, prefix, w) else {
            return self.base.seek(order, prefix, lo, w);
        };
        let mut row = None;
        self.scan(list, lo, None, w, &mut |value| {
            row = Some(value);
            false
        });
        row
    }

    fn count(&self, order: Order, prefix: &[u64], w: &mut Work) -> u64 {
        if let Some(list) = self.lookup(order, prefix, w) {
            w.read_bytes += 8;
            list.rows() as u64
        } else {
            self.base.count(order, prefix, w)
        }
    }

    fn intersect(&self, left: Tail, right: Tail, w: &mut Work, sink: &mut dyn FnMut(u64) -> bool) {
        if self.meet(left, right, w, Some(sink)).is_none() {
            self.base.intersect(left, right, w, sink);
        }
    }

    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.meet(left, right, w, None)
            .unwrap_or_else(|| self.base.intersect_count(left, right, w))
    }
}

pub(super) fn certify<const MODE: u8>(
    input: &[Triple],
    minimum: std::num::NonZeroUsize,
    budget: usize,
) -> io::Result<Accelerated<MODE>> {
    let base = Relation::build(input);
    let s = base.size();
    let limit = (s.payload + s.navigation + s.framing + s.replicas) / 25;
    let lists = admit::certify::<MODE>(&base, input, minimum, budget.min(limit as usize))?;
    Ok(Accelerated::new(base, lists))
}
