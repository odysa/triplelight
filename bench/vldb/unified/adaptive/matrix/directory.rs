//! Slot-directory construction, directional navigation and image validation.
use super::super::{
    image::{guard, Field, Input, Sink},
    packed::{lower, Packed},
    Policy, Strategy,
};
use super::{cover::Cover, margins::Corrections, pairing::Pairing, Completion};
use crate::contract::Work;
use std::{io, ops::Range};

enum Route {
    Slots,
    Paired(Pairing),
    Margins(Corrections),
    Covered(Cover),
}

pub(super) struct Directory {
    excess: [Packed; 2],
    by_column: Packed,
    targets: Packed,
    route: Route,
}

impl Directory {
    pub(super) fn build(
        dims: [usize; 2],
        pairs: &[[u32; 2]],
        policy: Policy,
        demand: impl Fn(usize, usize) -> u16,
    ) -> Self {
        let mut degree: [Vec<usize>; 2] = dims.map(|n| vec![0; n]);
        for &[i, j] in pairs {
            degree[0][i as usize] += 1;
            degree[1][j as usize] += 1;
        }
        let excess = std::array::from_fn(|side| {
            let mut total = 0;
            let values: Vec<_> = degree[side]
                .iter_mut()
                .enumerate()
                .map(|(i, v)| {
                    let before = total;
                    total += *v;
                    *v = before;
                    (total - i - 1) as u64
                })
                .collect();
            Packed::new(&values)
        });
        let covered = [Strategy::Cover, Strategy::Dual].contains(&policy.strategy);
        let margins = policy.strategy == Strategy::Margins || covered;
        let mut targets = pairs.iter().map(|p| u64::from(p[1])).collect::<Vec<_>>();
        let (by_column, route) = if policy.strategy.paired() {
            let visits: Vec<_> = (0..dims[1]).map(|j| demand(1, j)).collect();
            let (order, map) = Pairing::build(
                pairs,
                degree,
                &visits,
                policy.strategy == Strategy::Matched,
                policy.replicas.then_some(policy.prices),
            );
            (order, Route::Paired(map))
        } else if covered {
            let mut order = vec![0; pairs.len()];
            let mut at = degree[1].clone();
            for &[i, j] in pairs {
                let next = &mut at[j as usize];
                order[*next] = u64::from(i);
                *next += 1;
            }
            let cover = Cover::build(pairs, &degree, [&targets, &order], policy, demand);
            for i in &mut order {
                *i >>= 1;
            }
            (Packed::new(&order), Route::Covered(cover))
        } else {
            let mut order = vec![0u64; pairs.len()];
            for (slot, &[i, j]) in pairs.iter().enumerate() {
                let pos = &mut degree[1][j as usize];
                order[*pos] = if margins {
                    u64::from(i >> 1)
                } else {
                    slot as u64
                };
                *pos += 1;
            }
            (
                Packed::new(&order),
                if margins {
                    Route::Margins(Corrections::build(dims, pairs))
                } else {
                    Route::Slots
                },
            )
        };
        if margins {
            for j in &mut targets {
                *j >>= 1;
            }
        }
        Self {
            excess,
            by_column,
            route,
            targets: Packed::new(&targets),
        }
    }

    pub(super) fn target(
        &self,
        side: usize,
        i: usize,
        copy: Option<Completion>,
        work: &mut Work,
    ) -> (usize, usize) {
        let value = self.value(side, i, work);
        if let (Route::Covered(cover), Some(c)) = (&self.route, copy) {
            (i, 2 * value + cover.low(side, c, i, work))
        } else if self.grouped(side, copy) {
            (value, value >> 5)
        } else if side == 0 {
            (i, value)
        } else {
            (value, self.row(value, work))
        }
    }

    fn grouped(&self, side: usize, copy: Option<Completion>) -> bool {
        match self.route {
            Route::Slots => false,
            Route::Paired(_) => side == 1,
            Route::Margins(_) => true,
            Route::Covered(_) => copy.is_none(),
        }
    }

    fn value(&self, side: usize, i: usize, work: &mut Work) -> usize {
        let stream = if side == 0 {
            &self.targets
        } else {
            &self.by_column
        };
        stream.get(i, work) as usize
    }

    fn probe(&self, side: usize, row: usize, col: usize, work: &mut Work) -> bool {
        if row >= self.excess[side].len() {
            return false;
        }
        let Range { mut start, mut end } = self.range(side, row, work);
        let (col, direct) = if let Route::Covered(cover) = &self.route {
            if let Some(c) = cover.find(side, row, work) {
                (col, Some((cover, c)))
            } else {
                (col / 2, None)
            }
        } else {
            (col, None)
        };
        while start < end {
            let mid = start + (end - start) / 2;
            let mut target = self.value(side, mid, work);
            if let Some((cover, c)) = direct {
                target = target * 2 + cover.low(side, c, mid, work);
            }
            if target == col {
                return true;
            }
            if target < col {
                start = mid + 1;
            } else {
                end = mid;
            }
        }
        false
    }

    pub(super) fn paired_word(
        &self,
        side: usize,
        mut tag: usize,
        slots: &mut Range<usize>,
        origin: usize,
        copy: Option<Completion>,
        work: &mut Work,
    ) -> u64 {
        let base = (tag >> 5) * 64;
        let mut bits = 0;
        loop {
            let rows = match &self.route {
                Route::Paired(pairs) => pairs.lanes(tag, work),
                Route::Margins(_) | Route::Covered(_) => [tag * 2, tag * 2 + 1],
                Route::Slots => unreachable!(),
            };
            let mut next = (slots.start < slots.end).then(|| self.value(side, slots.start, work));
            if next == Some(tag) {
                bits |= 1u64 << (rows[0] - base);
                bits |= 1u64 << (rows[1] - base);
                slots.start += 1;
                next = (slots.start < slots.end).then(|| self.value(side, slots.start, work));
            } else {
                let lane = match &self.route {
                    Route::Paired(pairs) => {
                        if let Some(c) = copy {
                            pairs.low(c, slots.start - 1, work)
                        } else {
                            usize::from(!self.probe(0, rows[0], origin, work))
                        }
                    }
                    Route::Covered(_) => usize::from(!self.probe(1 - side, rows[0], origin, work)),
                    Route::Margins(fixes) => {
                        fixes.singleton(side, origin, tag, work).unwrap_or_else(|| {
                            usize::from(!self.probe(1 - side, rows[0], origin >> 1, work))
                        })
                    }
                    Route::Slots => unreachable!(),
                };
                bits |= 1u64 << (rows[lane] - base);
            }
            let Some(following) = next else {
                break;
            };
            if following >> 5 != tag >> 5 {
                break;
            }
            tag = following;
            slots.start += 1;
        }
        bits
    }

    fn range(&self, side: usize, i: usize, work: &mut Work) -> Range<usize> {
        let e = &self.excess[side];
        let start = if i == 0 {
            0
        } else {
            e.get(i - 1, work) as usize + i
        };
        let end = e.get(i, work) as usize + i + 1;
        start..end
    }

    pub(super) fn len(&self) -> usize {
        self.targets.len()
    }

    fn row(&self, slot: usize, work: &mut Work) -> usize {
        let rows = &self.excess[0];
        if self.by_column.len() == rows.len() {
            work.read_bytes += 8;
            return slot;
        }
        lower(0, rows.len(), |i| rows.get(i, work) as usize + i < slot)
    }

    pub(super) fn window(
        &self,
        tiled: bool,
        side: usize,
        origin: usize,
        limits: &Range<usize>,
        work: &mut Work,
    ) -> (Range<usize>, bool, Option<Completion>) {
        work.read_bytes += 1;
        let mut slots = self.range(side, if tiled { origin / 64 } else { origin }, work);
        let copy = match &self.route {
            Route::Paired(pairs) if side == 1 => pairs.copy(origin, slots.start, work),
            Route::Covered(cover) => cover.find(side, origin, work),
            _ => None,
        };
        let blocks = self.grouped(side, copy);
        let step = if tiled || blocks { 64 } else { 1 };
        if limits.start >= limits.end {
            slots.end = slots.start;
        } else if limits.start >= step {
            slots.start = lower(slots.start, slots.end, |i| {
                self.target(side, i, copy, work).1 < limits.start / step
            });
        }
        (slots, blocks, copy)
    }

    pub(super) fn save(&self, sink: &mut Sink, tiled: bool) -> io::Result<()> {
        let kind = match self.route {
            Route::Slots => u8::from(tiled),
            Route::Paired(_) => 2,
            Route::Margins(_) => 3,
            Route::Covered(_) => 4,
        };
        sink.put(&[kind], Field::Frame)?;
        let reverse = if kind >= 3 { Field::Data } else { Field::Index };
        self.excess[0].save(sink, Field::Data)?;
        self.excess[1].save(sink, reverse)?;
        self.by_column.save(sink, reverse)?;
        self.targets.save(sink, Field::Data)?;
        match &self.route {
            Route::Slots => {}
            Route::Paired(pairs) => pairs.save(sink)?,
            Route::Margins(fixes) => fixes.save(sink)?,
            Route::Covered(cover) => cover.save(sink)?,
        }
        Ok(())
    }

    pub(super) fn open(src: &mut Input, dims: [usize; 2], kind: u8) -> io::Result<Self> {
        let excess = [Packed::open(src)?, Packed::open(src)?];
        let by_column = Packed::open(src)?;
        let count = by_column.len();
        let mut work = Work::default();
        for side in 0..2 {
            let lane = &excess[side];
            guard(lane.len() == dims[side] && dims[side] <= count)?;
            let mut previous = 0;
            for i in 0..lane.len() {
                let current = lane.get(i, &mut work);
                guard(previous <= current)?;
                previous = current;
            }
            guard(previous == (count - lane.len()) as u64)?;
        }
        for i in 0..count {
            let limit = if kind >= 3 {
                dims[0].div_ceil(2)
            } else if kind == 2 {
                dims[0].div_ceil(8) * 4
            } else {
                count
            };
            guard(by_column.get(i, &mut work) < limit as u64)?;
        }
        let targets = Packed::open(src)?;
        let len = targets.len();
        guard(len == count)?;
        for i in 0..len {
            let limit = if kind >= 3 {
                dims[1].div_ceil(2)
            } else {
                dims[1]
            };
            guard(targets.get(i, &mut work) < limit as u64)?;
        }
        let route = match kind {
            2 => Route::Paired(Pairing::open(src, dims)?),
            3 => Route::Margins(Corrections::open(src, dims)?),
            4 => Route::Covered(Cover::open(src, &excess)?),
            _ => Route::Slots,
        };
        Ok(Self {
            excess,
            by_column,
            targets,
            route,
        })
    }
}

impl Strategy {
    fn paired(self) -> bool {
        [Self::Adjacent, Self::Matched].contains(&self)
    }
}
