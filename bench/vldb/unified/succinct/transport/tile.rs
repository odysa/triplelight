//! Bridge bounded output tiles with two monotone inverse walks. A
//! fixed high-O prefix preserves its input order. Within a predicate,
//! the induced PS ordinals also increase, then map to rising SP ranks.
mod owners;
use super::{footprint, width, Sink, Span, Sweep, Work};
use crate::contract::Order;
use owners::Owners;
use std::sync::OnceLock;

#[derive(Clone, Copy)]
enum Layout {
    Fixed(usize),
    Object { osp: bool, shift: usize },
}

trait Tag: Copy + Ord + Default + Into<u64> {
    fn key(value: u64) -> Self;
}

impl Tag for u32 {
    fn key(value: u64) -> Self {
        u32::try_from(value).expect("tile width checked before traversal")
    }
}

impl Tag for u64 {
    fn key(value: u64) -> Self {
        value
    }
}

impl Layout {
    fn pack(self, s: usize, p: usize) -> u64 {
        match self {
            Self::Fixed(_) => s as u64,
            Self::Object { osp, shift } => {
                let (a, b) = if osp { (s, p) } else { (p, s) };
                ((a as u64) << shift) | b as u64
            }
        }
    }

    fn flush<T: Tag>(self, o: u32, run: &mut [T], w: &mut Work, emit: &mut Sink) -> bool {
        match self {
            Self::Fixed(p) => run.iter().all(|&s| emit([s.into() as u32, p as u32, o], w)),
            Self::Object { osp, shift } => {
                if osp && !run.is_sorted() {
                    w.sorted += run.len() as u64;
                    run.sort_unstable();
                }
                let mask = ((1u64 << shift) - 1) as u32;
                run.iter().all(|&key| {
                    let key = key.into();
                    let a = (key >> shift) as u32;
                    let b = key as u32 & mask;
                    let (s, p) = if osp { (a, b) } else { (b, a) };
                    emit([s, p, o], w)
                })
            }
        }
    }
}

struct Tile<T> {
    tags: Vec<T>,
    tmp: Vec<T>,
    reuse: bool,
    owners: Option<Owners>,
}

impl<T: Tag> Tile<T> {
    fn new(capacity: usize, reuse: bool) -> Self {
        Self {
            tags: vec![T::default(); capacity],
            tmp: vec![T::default(); capacity],
            reuse,
            owners: None,
        }
    }

    fn planned(index: &Sweep<'_>, capacity: usize, reuse: bool, w: &mut Work) -> Self {
        let owners = Owners::configured(index, capacity * std::mem::size_of::<T>() / 4, w);
        Self {
            owners,
            ..Self::new(capacity, reuse)
        }
    }

    fn region(
        &mut self,
        index: &Sweep<'_>,
        layout: Layout,
        rows: Span,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let (first, edges) = match layout {
            Layout::Fixed(p) => (p, index.cuts.expand(rows.clone(), w)),
            Layout::Object { .. } => (0, 0..index.cuts.len()),
        };
        let matrix = index.objects;
        let cap = self.tags.len();
        static PULL: OnceLock<Option<bool>> = OnceLock::new();
        let pull = *PULL.get_or_init(|| match std::env::var("TL_SUCCINCT_STEP").as_deref() {
            Ok("pull") => Some(false),
            Ok("table") => Some(true),
            _ => None,
        });
        matrix.partitions(edges.clone(), cap, w, &mut |r, remaining, base, w| {
            let project = pull.filter(|_| r.len() <= cap && remaining < matrix.remaining());
            let mut edge_at = project
                .is_none()
                .then(|| matrix.back_cursor(remaining, self.reuse, w));
            let mut owner_at = self.owners.as_ref().map(|map| map.walk(first));
            let mut sp_at = owner_at
                .is_none()
                .then(|| index.index.predicates.back_cursor(0, self.reuse, w));
            let mut group_at = index.cuts.owner_cursor(w);
            let mut subject_at = index.index.subjects.owner_cursor(w);
            let mut previous = usize::MAX;
            let mut p = first;
            let mut groups = rows.clone();
            let mut tag = T::default();
            let mut resolve = |edge: usize, w: &mut Work| {
                let g = group_at(edge, w);
                if g != previous {
                    let s = if let Some(walk) = &mut owner_at {
                        let (which, s) = walk(g);
                        p = which;
                        s
                    } else if groups.contains(&g) && groups.len() == index.index.domain[0].len() {
                        g - groups.start
                    } else {
                        let (label, sp) = sp_at.as_mut().unwrap()(g, w);
                        if !groups.contains(&g) {
                            p = label;
                            groups = if index.index.domain[1].len() <= 256 {
                                index.index.p_rows(p, w)
                            } else {
                                g..g + 1
                            };
                        }
                        debug_assert_eq!(p, label);
                        subject_at(sp, w)
                    };
                    previous = g;
                    tag = T::key(layout.pack(s, p));
                }
                tag
            };
            let mut start = r.start;
            while start < r.end {
                let end = (start + cap).min(r.end);
                let labels = &mut self.tags[..end - start];
                if let Some(tables) = project {
                    let mut slot = 0;
                    matrix.project_prefix(
                        edges.clone(),
                        (remaining, base),
                        tables,
                        w,
                        |edge, w| {
                            labels[slot] = resolve(edge, w);
                            slot += 1;
                        },
                    );
                    debug_assert_eq!(slot, labels.len());
                } else {
                    for (value, position) in labels.iter_mut().zip(start..end) {
                        let (_, edge) = edge_at.as_mut().unwrap()(position, w);
                        *value = resolve(edge, w);
                    }
                }
                w.buffered += labels.len() as u64;
                if !matrix.carry_suffix(
                    (remaining, base),
                    start..end,
                    labels,
                    &mut self.tmp,
                    w,
                    &mut |o, run, w| layout.flush(o, run, w, emit),
                ) {
                    return false;
                }
                start = end;
            }
            true
        })
    }
}

impl Sweep<'_> {
    pub(super) fn try_tile(
        &self,
        order: Order,
        prefix: &[u64],
        threshold: usize,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        if self.cuts.len() < threshold
            || self.cuts.len() > u32::MAX as usize
            || order[0] != 2 && order != [1, 2, 0]
        {
            return false;
        }
        static WINDOW: OnceLock<(usize, bool)> = OnceLock::new();
        let (slots, reuse) = *WINDOW.get_or_init(|| {
            let cap = match std::env::var("TL_SUCCINCT_TILE").as_deref() {
                Ok("auto") => usize::MAX,
                Ok(text) => text.parse().unwrap_or(0),
                _ => 0,
            };
            let reuse = std::env::var("TL_SUCCINCT_STEP").as_deref() != Ok("seek");
            (cap, reuse)
        });
        if slots == 0 {
            return false;
        }
        let capacity = if slots == usize::MAX {
            let packed = order[0] != 2
                || width(self.index.domain[0].len()) + width(self.index.domain[1].len()) <= 32;
            if packed && footprint(self.cuts.len()) <= self.budget {
                return false;
            }
            1 << 20
        } else {
            slots
        };
        self.tiled(order, prefix, (capacity, threshold, reuse), w, emit)
    }

    pub(super) fn tiled(
        &self,
        order: Order,
        prefix: &[u64],
        options: (usize, usize, bool),
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let (cap, threshold, reuse) = options;
        let n = self.cuts.len();
        let capacity = cap.min(n).min(self.budget / 2);
        if capacity == 0 {
            return false;
        }
        if let [value] = prefix {
            let Some(p) = self.index.domain[1].lookup(*value, w) else {
                return true;
            };
            let groups = self.index.p_rows(p, w);
            let count = self.cuts.expand(groups.clone(), w).len();
            if count < threshold {
                return false;
            }
            Tile::<u32>::new(capacity.min(count), reuse).region(
                self,
                Layout::Fixed(p),
                groups,
                w,
                emit,
            );
            return true;
        }
        if order[0] == 1 {
            let mut tile = Tile::<u32>::planned(self, capacity, reuse, w);
            for p in 0..self.index.domain[1].len() {
                let groups = self.index.p_rows(p, w);
                if !tile.region(self, Layout::Fixed(p), groups, w, emit) {
                    break;
                }
            }
            return true;
        }
        let osp = order[1] == 0;
        let wide = width(self.index.domain[0].len()) + width(self.index.domain[1].len()) > 32;
        let capacity = if wide {
            capacity.min(self.budget / 4)
        } else {
            capacity
        };
        if capacity == 0 {
            return false;
        }
        // OSP needs every tie in the same temporary array. OPS and POS
        // can emit an arbitrarily large tie in stable source chunks.
        if osp
            && !self
                .objects
                .partitions(0..n, capacity, w, &mut |r, _, _, _| r.len() <= capacity)
        {
            return false;
        }
        let shift = width(self.index.domain[if osp { 1 } else { 0 }].len());
        let layout = Layout::Object { osp, shift };
        if wide {
            Tile::<u64>::planned(self, capacity, reuse, w).region(self, layout, 0..0, w, emit);
        } else {
            Tile::<u32>::planned(self, capacity, reuse, w).region(self, layout, 0..0, w, emit);
        }
        true
    }
}
