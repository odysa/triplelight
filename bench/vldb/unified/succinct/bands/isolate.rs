//! Move a set of complete object columns into PS ordinal space. A
//! detached edge has exactly one owner in that mask. The rest share a
//! projected hierarchy with the original object codes left unchanged.
use super::super::bits::Span;
use super::{
    malformed, width, Bands, Bits, Code, Decoder, Encoder, Head, Matrix, Orientation, Work,
};
use std::io;
mod choose;
mod cut;
mod frontier;
mod lanes;
mod live;
use lanes::{Hits, Lanes};
mod mask;
mod query;
mod shift;
mod support;
use support::Support;
#[cfg(test)]
mod tests;
mod transport;
mod vertical;
use live::Rows;
use mask::{price, Mask};
use vertical::Vertical;

type Sink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(in super::super) enum Mode {
    Global,
    Local,
    Lanes,
    Planes,
    Shift,
}

struct Column {
    code: usize,
    base: usize,
    hits: Hits,
}

pub(super) struct Detached {
    rows: usize,
    edges: usize,
    columns: Vec<Column>,
    lanes: Lanes,
    live: Rows,
    support: Support,
    inner: Bands,
}

impl Detached {
    pub(super) fn edges(&self) -> usize {
        self.edges
    }
    pub(super) fn rows(&self) -> usize {
        self.rows
    }

    pub(super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        let k = self.columns.len() as u64;
        let fork = u64::from(self.inner.is_forked());
        out.header(&[k
            | (fork << 32)
            | (self.live.tag() << 33)
            | (self.support.tag() << 35)
            | ((self.lanes.count() as u64) << 37)])?;
        self.live.encode(out)?;
        self.support.encode(out)?;
        self.lanes.encode(&self.columns, out)?;
        self.inner.encode(out)
    }
}

impl Bands {
    fn isolated(split: Detached) -> Self {
        Self {
            starts: Bits::starts(0, std::iter::empty()),
            labels: Matrix::new(vec![], 1, false),
            head: Head::Detached(Box::new(split)),
            shift: 0,
            child: None,
            excess: None,
            navigation: Default::default(),
        }
    }

    pub(super) fn detached(&self) -> Option<&Detached> {
        if let Head::Detached(split) = &self.head {
            Some(split)
        } else {
            None
        }
    }

    pub(in super::super) fn is_detached(&self) -> bool {
        self.detached().is_some()
    }

    pub(in super::super) fn moved(&self) -> Option<Mode> {
        let split = self.detached()?;
        Some(if split.lanes.shifted() {
            Mode::Shift
        } else if split.lanes.vertical() {
            Mode::Planes
        } else if split.lanes.count() > 0 {
            Mode::Lanes
        } else if split.support.tag() != 0 {
            Mode::Local
        } else {
            Mode::Global
        })
    }

    pub(super) fn detach<C: Code>(
        input: Vec<C>,
        mut positions: Vec<usize>,
        objects: usize,
        toll: u32,
        guard: bool,
        mode: Mode,
    ) -> Self {
        // The scatter emits delimiter locations in SP processing order.
        // Bits::starts accepts them directly. The Patricia walk and
        // masks require their physical PS ordinal order.
        if !positions.is_sorted() {
            let cuts = Bits::starts(input.len(), positions.iter().copied());
            positions.clear();
            positions.extend(cuts.positions());
        }
        let policy = Orientation::Ternary(None);
        let Some(plan) = choose::best(&input, &positions, objects, toll) else {
            return Self::forks(input, positions, objects, policy);
        };
        if plan.selected.is_empty() {
            return Self::forks(input, positions, objects, policy);
        }
        let rows = positions.len();
        let edges = input.len();
        let mut slot = vec![usize::MAX; objects];
        let mut batches = Vec::with_capacity(plan.selected.len());
        let mut residual = edges;
        let mut fee = 16;
        for &(code, count) in &plan.selected {
            slot[code] = batches.len();
            batches.push(Vec::with_capacity(count));
            residual -= count;
            fee += price(rows, count) + toll as usize;
        }
        let mut kept = Vec::with_capacity(residual);
        let mut begins = Vec::with_capacity(rows.min(residual));
        let mut live = Vec::with_capacity(rows.min(residual));
        for (row, &start) in positions.iter().enumerate() {
            let end = positions.get(row + 1).copied().unwrap_or(edges);
            let before = kept.len();
            for &label in &input[start..end] {
                let id = slot[label.value()];
                if id == usize::MAX {
                    kept.push(label);
                } else {
                    batches[id].push(row as u32);
                }
            }
            if kept.len() > before {
                begins.push(before);
                live.push(row);
            }
        }
        drop(slot);
        fee += live::price(rows, live.len());
        let (support, saved, g) = if mode != Mode::Global {
            Support::plan(
                rows,
                live.len(),
                &mut batches,
                matches!(mode, Mode::Lanes | Mode::Planes | Mode::Shift),
            )
        } else {
            (Support::Global, 0, 0)
        };
        fee -= saved;
        let d = support.universe(rows);
        // Keep A53's certificate and decision surface. Offer a different
        // encoding only after verifying its exact incremental saving.
        let saving = if matches!(mode, Mode::Planes | Mode::Shift) {
            Lanes::vertical_savings(g, d, &batches)
        } else {
            0
        };
        fee -= saving;
        let shift = if g == 0 && mode == Mode::Shift {
            shift::Plan::price(d, &batches)
        } else {
            None
        };
        let g = if let Some(plan) = &shift {
            let (count, gain) = plan.stats();
            fee -= gain;
            count
        } else {
            g
        };
        let (suffix, h) = Self::projected_price(&kept, &begins, objects);
        fee += suffix - 8 * usize::from(h > 0);
        assert!(fee <= plan.bytes && plan.depth <= width(objects));
        if guard && fee >= Self::projected_price(&input, &positions, objects).0 {
            drop((batches, kept, begins, live));
            return Self::forks(input, positions, objects, policy);
        }
        drop((input, positions));
        let map = Rows::build(rows, &live);
        drop(live);
        let lanes = if let Some(plan) = shift {
            Lanes::build_shifted(plan, &mut batches)
        } else {
            Lanes::build(g, d, &batches, saving != 0)
        };
        let mut columns = Vec::with_capacity(plan.selected.len());
        let mut base = residual;
        for ((code, count), hits) in plan.selected.into_iter().zip(batches) {
            debug_assert_eq!(count, hits.len());
            let hits = if g == 0 {
                Hits::Mask(Mask::build(d, &hits))
            } else {
                lanes.column(columns.len(), d)
            };
            debug_assert_eq!(hits.len(), count);
            columns.push(Column { code, base, hits });
            base += count;
        }
        let inner = Self::forks(kept, begins, objects, Orientation::Ternary(Some(h)));
        Self::isolated(Detached {
            rows,
            edges,
            columns,
            lanes,
            live: map,
            support,
            inner,
        })
    }

    pub(in super::super) fn decode_isolated(
        input: &mut Decoder,
        n: usize,
        m: usize,
        objects: usize,
        mode: Mode,
    ) -> io::Result<Self> {
        let tag = input.word()?;
        let k = tag as u32 as usize;
        let forks = tag & (1 << 32) != 0;
        if k == 0 || k > objects || n > u32::MAX as usize || m == 0 {
            return Err(malformed());
        }
        let g = (tag >> 37) as usize;
        let kind = (tag >> 35) & 3;
        if (g != 0) != matches!(mode, Mode::Lanes | Mode::Planes | Mode::Shift)
            || (g == 0 && (kind != 0) != (mode == Mode::Local))
        {
            return Err(malformed());
        }
        let live = Rows::decode(input, m, (tag >> 33) & 3)?;
        let retained = live.rank(m, &mut Work::default());
        let support = Support::decode(input, m, &live, retained, kind)?;
        let d = support.universe(m);
        let (lanes, mut columns, residual) = if g > 0 {
            let (lanes, columns) = Lanes::decode(input, g, d, k, objects, mode, n)?;
            lanes.check_holes(kind, &live)?;
            let count = columns
                .last()
                .map(|c| c.base + c.hits.len())
                .ok_or_else(malformed)?;
            (lanes, columns, n - count)
        } else {
            let mut columns: Vec<Column> = Vec::new();
            let mut residual = n;
            for _ in 0..k {
                let header = input.word()?;
                let code = header as u32 as usize;
                let t = (header >> 32) as usize;
                if code >= objects
                    || columns.last().is_some_and(|prev| prev.code >= code)
                    || t > residual
                {
                    return Err(malformed());
                }
                let hits = Hits::Mask(Mask::decode(input, d, t)?);
                columns.push(Column {
                    code,
                    base: n - residual,
                    hits,
                });
                residual -= t;
            }
            (Lanes::default(), columns, residual)
        };
        if kind != 0 && d > n - residual {
            return Err(malformed());
        }
        if retained > residual
            || (residual == 0) != (retained == 0)
            || (k == objects) != (residual == 0)
        {
            return Err(malformed());
        }
        for column in &mut columns {
            column.base += residual;
        }
        let inner = if forks {
            Self::decode_tree(
                input,
                residual,
                retained,
                objects,
                super::StreamKind::Projected,
            )?
        } else {
            Self::decode(input, residual, retained, objects, 0)?
        };
        Ok(Self::isolated(Detached {
            rows: m,
            edges: n,
            columns,
            lanes,
            live,
            support,
            inner,
        }))
    }
}
