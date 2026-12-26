//! A bounded secondary option for the succinct trial. Both POS and OPS
//! spellings share the same subject residuals. Other orders and specialized
//! joins remain on D. No persistent extra bytes when all candidates fail.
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
use std::sync::Mutex;

// The format byte is part of the wire magic. Compile out the other
// formats in each arm, including their per-block statistics.
pub(super) const PACKED: u8 = b'P';
pub(super) const WIDE: u8 = b'W';
pub(super) const STRIDE: u8 = b'S';

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid reverse-list image")
}

#[derive(Default, Serialize)]
struct Meter {
    lookups: u64,
    comparisons: u64,
    hits: u64,
    fence_probes: u64,
    block_headers: u64,
    opened_blocks: u64,
}

pub(super) struct Accelerated<const MODE: u8> {
    base: Relation,
    lists: Vec<Posting<MODE>>,
    // Combine once per call, never inside a sink or per decoded subject.
    meter: Mutex<Meter>,
}

impl<const MODE: u8> Accelerated<MODE> {
    fn new(base: Relation, lists: Vec<Posting<MODE>>) -> Self {
        Self {
            base,
            lists,
            meter: Mutex::default(),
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
        let mut total = self.meter.lock().unwrap();
        total.fence_probes += meter.fence_probes;
        total.block_headers += meter.block_headers;
        total.opened_blocks += meter.opened_blocks;
    }

    pub(super) fn trace(&self) -> Value {
        let usage = std::mem::take(&mut *self.meter.lock().unwrap());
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

impl<const MODE: u8> Index for Accelerated<MODE> {
    const NAME: &'static str = match MODE {
        PACKED => "D-lists",
        WIDE => "D-lists-wide",
        STRIDE => "D-lists-stride",
        _ => panic!("unknown reverse posting format"),
    };
    const METERED: bool = true;

    fn build(input: &[Triple]) -> Self {
        let base = Relation::build(input);
        let s = base.size();
        let limit = (s.payload + s.navigation + s.framing + s.replicas) / 25;
        let lists = admit::choose::<MODE>(&base, input, limit as usize);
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
        self.base.intersect(left, right, w, sink);
    }

    fn intersect_count(&self, left: Tail, right: Tail, w: &mut Work) -> u64 {
        self.base.intersect_count(left, right, w)
    }
}
