//! Online merge of moved columns as each predicate first needs them.
//! A slot receives strictly consecutive PS ordinals. Slots may interleave
//! in any order. A declined slot immediately reuses ordinary row lookup.
use super::super::credit::{Credit, Purchase, Space, WindowMode};
use super::{width, Bands, Detached, Sink, Span, Work};
use std::cmp::Reverse;
use std::collections::{binary_heap::PeekMut, BinaryHeap};
use std::mem::size_of;

// A column is sorted by PS owner. Column ordinals are in increasing O
// order, so their tie order is the required tie order between heads.
type Head = Reverse<[u32; 4]>; // PS owner, column, current rank, end
type Merge = BinaryHeap<Head>;

enum State {
    Cold,
    Waiting(u32),
    Declined,
    Ready(Merge),
}

impl Space {
    /// A sparse predicate buys only the active columns. During growth
    /// the old and new arrays are simultaneously resident and charged.
    fn append(&mut self, v: &mut Vec<Head>, head: Head, bound: usize, w: &mut Work) -> bool {
        if v.len() == v.capacity() {
            let slots = (v.len() * 2).max(1).min(bound);
            if !self.permit(slots * size_of::<Head>()) {
                return false;
            }
            let mut dst = Vec::with_capacity(slots);
            dst.extend_from_slice(v);
            w.buffered += v.len() as u64;
            self.give_back(v.capacity() * size_of::<Head>());
            *v = dst;
        }
        v.push(head);
        w.buffered += 1;
        true
    }

    fn release(&mut self, heap: &mut Merge) {
        self.give_back(heap.capacity() * size_of::<Head>());
        *heap = Merge::new();
    }
}

#[derive(Default)]
struct Meter {
    touched: u64,
    scalar: u64,
    started: u64,
    probes: u64,
    seeded: u64,
    direct: u64,
    declined: u64,
}

pub(in super::super::super) struct Frontier<'a> {
    split: &'a Detached,
    slots: Vec<State>,
    windows: Vec<Credit>,
    objects: Span,
    space: Space,
    meter: Meter,
}

impl Bands {
    pub(in super::super::super) fn frontier(
        &self,
        slots: usize,
        objects: usize,
        words: usize,
        mode: WindowMode,
        w: &mut Work,
    ) -> Option<Frontier<'_>> {
        let split = self.detached()?;
        if split.lanes.count() != 0 || split.edges > u32::MAX as usize || slots > 65536 {
            return None;
        }
        let mut space = Space::new(words);
        if mode.accounts() {
            // k active heads per slot plus an old allocation during
            // growth. No packet may displace a future mask queue.
            space.protect(
                (slots + 1)
                    .saturating_mul(split.columns.len())
                    .saturating_mul(size_of::<Head>()),
            );
        }
        if !space.permit(slots * size_of::<State>()) {
            return None;
        }
        w.buffered += slots as u64;
        Some(Frontier {
            windows: Credit::directory(slots, mode, objects, &mut space, w),
            split,
            objects: 0..1 << width(objects),
            slots: (0..slots).map(|_| State::Cold).collect(),
            space,
            meter: Meter::default(),
        })
    }
}

struct Active<'a> {
    heads: &'a mut Merge,
    credit: Option<&'a mut Credit>,
    space: &'a mut Space,
    meter: &'a mut Meter,
}

impl Detached {
    fn prepare(&self, rows: Span, w: &mut Work, space: &mut Space, meter: &mut Meter) -> State {
        meter.started += 1;
        let local = self.direct(&rows, w);
        if local.is_empty() {
            return State::Ready(Merge::new());
        }
        let mut heads = Vec::new();
        for (i, c) in self.columns.iter().enumerate() {
            meter.probes += 1;
            w.read_bytes += 8;
            let ranks = c.hits.map(local.clone(), w);
            if ranks.is_empty() {
                continue;
            }
            let owner = self.logical(c.hits.owner(ranks.start, w), w);
            debug_assert!(rows.contains(&owner));
            let head = Reverse([owner as u32, i as u32, ranks.start as u32, ranks.end as u32]);
            if !space.append(&mut heads, head, self.columns.len(), w) {
                space.give_back(heads.capacity() * size_of::<Head>());
                meter.declined += 1;
                return State::Declined;
            }
        }
        meter.seeded += heads.len() as u64;
        w.sorted += heads.len() as u64;
        State::Ready(Merge::from(heads))
    }

    fn merge_row(
        &self,
        active: Active<'_>,
        current: (usize, &Span),
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let Active {
            heads: heap,
            credit,
            space,
            meter,
        } = active;
        let (row, objects) = current;
        let mut advance = |limit: usize, w: &mut Work, emit: &mut Sink| {
            while let Some(&Reverse([owner, index, at, end])) = heap.peek() {
                debug_assert!(owner as usize >= row);
                if owner as usize != row {
                    break;
                }
                let c = &self.columns[index as usize];
                w.read_bytes += 8;
                if c.code >= limit {
                    break;
                }
                meter.direct += 1;
                if !emit(c.code, w) {
                    return false;
                }
                let mut first = heap.peek_mut().unwrap();
                if at + 1 == end {
                    PeekMut::pop(first);
                } else {
                    let next = self.logical(c.hits.owner((at + 1) as usize, w), w);
                    debug_assert!(next > row);
                    *first = Reverse([next as u32, index, at + 1, end]);
                    w.buffered += 1;
                    w.sorted += 1;
                }
            }
            true
        };
        if let Some(stream) = credit {
            let owners = self.live.map(&(row..row + 1), w);
            if !owners.is_empty() {
                let mut deliver = |o, w: &mut Work| advance(o, w, emit).then(|| emit(o, w));
                let mut retained =
                    |space: &mut Space,
                     w: &mut Work,
                     send: &mut dyn FnMut(usize, &mut Work) -> Option<bool>| {
                        stream.map_end(&self.inner, objects.end, space, w, |stop, w| {
                            self.live.rank(stop, w)
                        });
                        stream.visit(&self.inner, owners.start, objects, space, w, send)
                    };
                let more = if !space.licensed() {
                    retained(space, w, &mut deliver)
                } else if let Some(reply) = space.report(&self.inner, owners.start, w, &mut deliver)
                {
                    reply
                } else {
                    let start = w.read_bytes;
                    let mut outside = 0;
                    let reply = retained(space, w, &mut |o, w| {
                        let before = w.read_bytes;
                        let value = deliver(o, w);
                        outside += w.read_bytes - before;
                        value
                    });
                    space.rent(w.read_bytes - start - outside);
                    reply
                };
                if !more {
                    return false;
                }
            }
        } else {
            let kept = self.internal(&(row..row + 1), w);
            if !kept.is_empty()
                && !self.inner.row(kept, objects.clone(), w, &mut |o, w| {
                    advance(o, w, emit) && emit(o, w)
                })
            {
                return false;
            }
        }
        advance(objects.end, w, emit)
    }
}

impl Frontier<'_> {
    pub(in super::super::super) fn reporting(&mut self, policy: Purchase, window: WindowMode) {
        // Future heads are protected only in the accounted modes.
        if window.accounts() && !self.windows.is_empty() {
            self.space.license(&self.split.inner, policy);
        }
    }

    pub(in super::super::super) fn receipt(&self) -> [u64; 12] {
        self.space.receipt()
    }

    pub(in super::super::super) fn counters(&self) -> [u64; 8] {
        let m = &self.meter;
        [
            m.touched,
            m.scalar,
            m.started,
            m.probes,
            m.seeded,
            m.direct,
            m.declined,
            self.space.peak(),
        ]
    }

    pub(in super::super::super) fn window_counters(&self) -> [u64; 15] {
        self.space.counters()
    }

    /// PSO needs just one slot, reused when the outer predicate changes.
    pub(in super::super::super) fn reset(&mut self) {
        if let State::Ready(queue) = &mut self.slots[0] {
            self.space.release(queue);
        }
        self.slots[0] = State::Cold;
        if let Some(stream) = self.windows.first_mut() {
            stream.reset(&mut self.space);
        }
    }

    pub(in super::super::super) fn row(
        &mut self,
        slot: usize,
        row: usize,
        end: impl FnOnce(&mut Work) -> usize,
        delay: u32,
        w: &mut Work,
        emit: &mut Sink,
    ) -> bool {
        let state = &mut self.slots[slot];
        if matches!(state, State::Cold) {
            self.meter.touched += 1;
            *state = State::Waiting(delay);
        }
        if let State::Waiting(remaining) = state {
            if *remaining == 0 {
                let stop = end(w);
                *state = self
                    .split
                    .prepare(row..stop, w, &mut self.space, &mut self.meter);
                if matches!(state, State::Ready(_)) {
                    if let Some(stream) = self.windows.get_mut(slot) {
                        stream.bind(stop, w, |s, w| self.split.live.rank(s, w));
                    }
                }
            } else {
                *remaining -= 1;
            }
        }
        if let State::Ready(heap) = state {
            let active = Active {
                heads: heap,
                credit: self.windows.get_mut(slot),
                space: &mut self.space,
                meter: &mut self.meter,
            };
            let more = self.split.merge_row(active, (row, &self.objects), w, emit);
            if heap.is_empty() && heap.capacity() != 0 {
                self.space.release(heap);
            }
            return more;
        }
        self.meter.scalar += 1;
        self.split
            .leaves(row..row + 1, &self.objects, w, &mut |code, _, w| {
                emit(code, w)
            })
    }
}
