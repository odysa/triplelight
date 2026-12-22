//! Unsplit PS coordinates allow a cheaper, late-starting directory.
//! A small interruption leaves the whole allocation untouched. Once the
//! scan advances, only reached pages buy per-predicate window state.
use super::{size_of, width, Bands, Credit, Purchase, Space, WindowMode, Work, MIN};
use std::ops::Range;

const PAGE: usize = 64;

#[derive(Default)]
struct Page {
    tried: bool,
    credits: Vec<Credit>,
}

pub(in super::super::super) struct RootSlots<'a> {
    index: &'a Bands,
    space: Space,
    mode: WindowMode,
    slots: usize,
    pages: Vec<Page>,
    objects: Range<usize>,
    initial: u64,
    end_bound: u64,
    started: u64,
    allocated: u64,
    direct: u64,
}

impl Bands {
    pub(in super::super::super) fn root_slots(
        &self,
        slots: usize,
        objects: usize,
        words: usize,
        mode: WindowMode,
        end_bound: u64,
        w: &Work,
    ) -> Option<RootSlots<'_>> {
        if slots > 1 << 16
            || objects > 1 << 31
            || self.edges() > u32::MAX as usize
            || !(self.flat().is_some() || self.is_forked() || self.is_clipped())
            || !(mode.accounts() || mode == WindowMode::Off)
        {
            return None;
        }
        let domain = 1 << width(objects);
        Some(RootSlots {
            index: self,
            space: Space::new(words),
            mode: if self.scalar_floor(width(domain)) == 0 {
                WindowMode::Off
            } else if mode == WindowMode::Refund
                && std::env::var("TL_SUCCINCT_ROOT_CREDIT").as_deref() == Ok("observe")
            {
                WindowMode::Observed
            } else {
                mode
            },
            slots,
            pages: Vec::new(),
            objects: 0..domain,
            initial: w.decoded,
            end_bound,
            started: 0,
            allocated: 0,
            direct: 0,
        })
    }
}

impl Credit {
    /// For the root index the PS end is already a retained coordinate.
    /// Acquire it only when the predicate can pay even for a sparse cut.
    fn bind_root(
        &mut self,
        end: impl FnOnce(&mut Work) -> usize,
        floor: u64,
        end_bound: u64,
        space: &mut Space,
        w: &mut Work,
    ) {
        if self.end != 0 {
            return;
        }
        self.pending = true;
        if self.served < MIN || self.served as u64 * floor / 4 < end_bound {
            return;
        }
        let before = w.read_bytes;
        self.end = end(w);
        self.pending = false;
        let bytes = w.read_bytes - before;
        debug_assert!(bytes <= end_bound && self.expense == 0);
        self.expense += bytes;
        space.count.plan_reads += bytes;
    }
}

impl RootSlots<'_> {
    fn admit(&mut self, slot: usize, w: &mut Work) -> bool {
        if self.mode == WindowMode::Off || w.decoded - self.initial < MIN as u64 {
            return false;
        }
        if self.pages.is_empty() {
            let n = self.slots.div_ceil(PAGE);
            if !self.space.permit(n * size_of::<Page>()) {
                self.mode = WindowMode::Off;
                self.space.count.denied += 1;
                return false;
            }
            self.pages = (0..n).map(|_| Page::default()).collect();
            w.buffered += n as u64;
        }
        let page = &mut self.pages[slot / PAGE];
        if !page.tried {
            let n = PAGE.min(self.slots - slot / PAGE * PAGE);
            page.tried = true;
            page.credits = Credit::directory(n, self.mode, self.objects.end, &mut self.space, w);
            self.allocated += u64::from(!page.credits.is_empty());
        }
        !page.credits.is_empty()
    }

    /// A continuous PS walk charges one shared controller. The public
    /// trace still counts individual predicates that reached that state.
    pub(in super::super::super) fn tracking(&self) -> bool {
        self.started != 0
    }

    /// Only PSO reuses one credit slot across independent predicates.
    pub(in super::super::super) fn reset(&mut self) {
        if let Some(credit) = self.pages.first_mut().and_then(|p| p.credits.first_mut()) {
            credit.reset(&mut self.space);
        }
    }

    pub(in super::super::super) fn reporting(&mut self, policy: Purchase) {
        self.space.license(self.index, policy);
    }

    pub(in super::super::super) fn ordered_end(&mut self, end: usize) {
        self.space.ordered_end(end)
    }

    pub(in super::super::super) fn range(&self) -> [u64; 9] {
        self.space.range()
    }

    pub(in super::super::super) fn receipt(&self) -> [u64; 12] {
        self.space.receipt()
    }

    pub(in super::super::super) fn row(
        &mut self,
        slot: usize,
        row: usize,
        end: impl FnOnce(&mut Work) -> usize,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> bool,
    ) -> bool {
        if !self.space.licensed() {
            return self.step(slot, row, end, w, emit);
        }
        if let Some(more) = self
            .space
            .report(self.index, row, w, &mut |x, w| Some(emit(x, w)))
        {
            return more;
        }
        let more = self.step(slot, row, end, w, emit);
        self.space
            .settle(self.index, row, w, more, &mut |x, w| Some(emit(x, w)))
    }

    pub(in super::super::super) fn events(&self) -> [u64; 4] {
        self.space.events()
    }

    fn step(
        &mut self,
        slot: usize,
        row: usize,
        end: impl FnOnce(&mut Work) -> usize,
        w: &mut Work,
        emit: &mut dyn FnMut(usize, &mut Work) -> bool,
    ) -> bool {
        if !self.admit(slot, w) {
            self.direct += 1;
            let group = self.index.axis().group(row, w);
            if !self.index.is_forked() {
                self.space.group_length(group.len());
            }
            return self.index.row(group, self.objects.clone(), w, &mut |x, w| {
                let before = w.read_bytes;
                let more = emit(x, w);
                self.space
                    .after(self.index, row, before, w, Some(more))
                    .unwrap()
            });
        }
        let credit = &mut self.pages[slot / PAGE].credits[slot % PAGE];
        self.started += u64::from(credit.seen == 0);
        let floor = self.index.scalar_floor(width(self.objects.end));
        credit.bind_root(end, floor, self.end_bound, &mut self.space, w);
        credit.visit(
            self.index,
            row,
            &self.objects,
            &mut self.space,
            w,
            |o, w| Some(emit(o, w)),
        )
    }

    pub(in super::super::super) fn counters(&self) -> [u64; 28] {
        let mut trace = [0; 28];
        trace[0] = self.started;
        trace[1] = self.direct;
        trace[2] = self.allocated;
        trace[7] = self.space.peak();
        trace[13..].copy_from_slice(&self.space.counters());
        trace
    }
}
