//! Experimental predicate-local, bidirectional edge ownership. The only
//! dependency is the shared ID relation contract.
mod bands;
mod cut;
mod image;
mod matrix;
mod packed;
mod scan;
mod tail;
mod tiles;

use crate::contract::{Index, Order, Size, Triple, Work};
use image::{guard, Field, Input, Sink};
use matrix::Matrix;
use packed::{lower, Axis};
use std::{collections::BTreeMap, io, ops::Range};
pub use tiles::Prices;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Strategy {
    Auto,
    Sparse,
    Tiled,
    Masked,
    Adjacent,
    Matched,
    Margins,
    Cover,
    Dual,
    Bands,
    Balanced,
    Anchors,
    Pruned,
}

impl Strategy {
    fn addressed(self) -> bool {
        [Self::Anchors, Self::Pruned].contains(&self)
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Policy {
    pub strategy: Strategy,
    pub replicas: bool,
    pub prices: Prices,
    pub band_bits: Option<u8>,
}

impl Default for Policy {
    fn default() -> Self {
        Self {
            strategy: Strategy::Auto,
            replicas: false,
            prices: Prices::default(),
            band_bits: None,
        }
    }
}

struct Part {
    predicate: u64,
    count: usize,
    axes: [Axis; 2],
    grid: Matrix,
}

impl Part {
    fn build(
        predicate: u64,
        edges: Vec<[u64; 2]>,
        policy: Policy,
        demand: &impl Fn(u64, bool, u64) -> u16,
    ) -> Self {
        let count = edges.len();
        assert!(
            u32::try_from(count).is_ok(),
            "one predicate exceeds u32 slots"
        );
        let mut columns: Vec<_> = edges.iter().map(|e| e[1]).collect();
        columns.sort_unstable();
        columns.dedup();
        let mut rows = Vec::new();
        let mut pairs = Vec::with_capacity(count);
        for [s, o] in edges {
            if rows.last() != Some(&s) {
                rows.push(s);
            }
            let j = columns.binary_search(&o).unwrap();
            pairs.push([(rows.len() - 1) as u32, j as u32]);
        }
        let labels = [rows, columns];
        let grid = Matrix::build(
            labels.each_ref().map(Vec::len),
            pairs,
            policy,
            |side, rank| demand(predicate, side == 1, labels[side][rank]),
        );
        Self {
            predicate,
            count,
            axes: labels.each_ref().map(|v| Axis::new(v)),
            grid,
        }
    }

    fn save(&self, sink: &mut Sink) -> io::Result<()> {
        sink.put(&self.predicate.to_le_bytes(), Field::Data)?;
        sink.u32(self.count)?;
        for axis in &self.axes {
            axis.save(sink)?;
        }
        self.grid.save(sink)
    }

    fn open(src: &mut Input) -> io::Result<Self> {
        let predicate = src.u64()?;
        let count = src.u32()?;
        let axes = [Axis::open(src)?, Axis::open(src)?];
        let dims = axes.each_ref().map(Axis::len);
        guard(dims[0] <= count && dims[1] <= count)?;
        let grid = Matrix::open(src, dims, count)?;
        Ok(Self {
            predicate,
            count,
            axes,
            grid,
        })
    }
}

pub struct Relation {
    parts: Vec<Part>,
    count: u64,
}

impl Relation {
    /// Use only training demands. The callback takes the predicate, the
    /// reverse direction flag and the ID from that direction's fixed axis.
    pub fn with_policy(
        sorted: &[Triple],
        policy: Policy,
        demand: impl Fn(u64, bool, u64) -> u16,
    ) -> Self {
        let mut by_predicate = BTreeMap::<u64, Vec<[u64; 2]>>::new();
        let mut previous = None;
        let mut count = 0;
        for &row in sorted {
            if let Some(prior) = previous {
                assert!(prior <= row, "expected ascending SPO");
                if prior == row {
                    continue;
                }
            }
            let [s, p, o] = row;
            by_predicate.entry(p).or_default().push([s, o]);
            previous = Some(row);
            count += 1;
        }
        let parts = by_predicate
            .into_iter()
            .map(|(p, e)| Part::build(p, e, policy, &demand))
            .collect();
        Self { parts, count }
    }

    fn predicate_range(&self, range: RangeIds, work: &mut Work) -> Range<usize> {
        let mut at = |key| {
            lower(0, self.parts.len(), |i| {
                work.read_bytes += 8;
                self.parts[i].predicate < key
            })
        };
        let start = if range.lo == 0 { 0 } else { at(range.lo) };
        let end = range.hi.map_or(self.parts.len(), &mut at);
        start..end.max(start)
    }

    fn part(&self, p: u64, work: &mut Work) -> Option<&Part> {
        let index = lower(0, self.parts.len(), |i| {
            work.read_bytes += 8;
            self.parts[i].predicate < p
        });
        let part = self.parts.get(index)?;
        work.read_bytes += 8;
        (part.predicate == p).then_some(part)
    }

    fn image(&self, dest: Option<&mut dyn io::Write>) -> io::Result<Size> {
        let mut sink = Sink::new(dest)?;
        sink.u32(self.parts.len())?;
        sink.put(&self.count.to_le_bytes(), Field::Frame)?;
        for part in &self.parts {
            part.save(&mut sink)?;
        }
        sink.finish()
    }
}

#[derive(Clone, Copy, Default)]
struct RangeIds {
    lo: u64,
    hi: Option<u64>,
}

impl RangeIds {
    fn ranks(self, axis: &Axis, work: &mut Work) -> Range<usize> {
        let lo = if self.lo == 0 {
            0
        } else {
            axis.lower(self.lo, work)
        };
        let hi = self.hi.map_or(axis.len(), |v| axis.lower(v, work));
        lo..hi.max(lo)
    }
}

impl Index for Relation {
    const NAME: &'static str = "adaptive";
    const METERED: bool = true;

    fn build(sorted: &[Triple]) -> Self {
        Self::with_policy(sorted, Policy::default(), |_, _, _| 1)
    }

    fn size(&self) -> Size {
        self.image(None).unwrap()
    }

    fn write(&self, out: &mut dyn io::Write) -> io::Result<()> {
        self.image(Some(out)).map(|_| ())
    }

    fn open(image: &[u8]) -> io::Result<Self> {
        let mut src = Input::new(image)?;
        let n = src.u32()?;
        let count = src.u64()?;
        guard(n as u64 <= count && n <= image.len() / 12)?;
        let mut parts = Vec::new();
        let mut previous = None;
        let mut observed = 0;
        for _ in 0..n {
            let part = Part::open(&mut src)?;
            guard(previous.is_none_or(|p| p < part.predicate))?;
            previous = Some(part.predicate);
            observed += part.count as u64;
            parts.push(part);
        }
        guard(observed == count)?;
        src.finish()?;
        Ok(Self { parts, count })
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
        self.scan(order, prefix, lo, hi, work, emit)
    }

    fn count(&self, order: Order, prefix: &[u64], work: &mut Work) -> u64 {
        self.cardinality(order, prefix, work)
    }

    fn intersect(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
        emit: &mut dyn FnMut(u64) -> bool,
    ) {
        self.match_tails(left, right, work, Some(emit));
    }

    fn intersect_count(
        &self,
        left: (Order, [u64; 2]),
        right: (Order, [u64; 2]),
        work: &mut Work,
    ) -> u64 {
        self.match_tails(left, right, work, None)
    }
}
