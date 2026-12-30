//! Continue a weighted page across sparse PSO gaps. The sorted POS-to-PSO
//! inverses partition matching PSO positions. Their minimum pending entries
//! give the next hit without testing unrelated rows.
use super::super::invalid;
use super::{Page, Relation, TermId, Window, check, io};

impl Window {
    fn select(&mut self, outer: &Relation, probes: &mut u64) {
        *probes += 1;
        self.cut = outer.slot(self.start as usize) as u32;
    }

    // Reuse the WINDOW interval for one positive label. Start denotes
    // the first pending POS ordinal, cut its physical PSO position.
    fn seek(&mut self, outer: &Relation, from: usize, inner_end: usize, probes: &mut u64) -> bool {
        if outer.inverse.n == 0 {
            self.start = self.start.max(from as u32);
        } else {
            let mut hi = self.end;
            while self.start < hi {
                let mid = self.start + (hi - self.start) / 2;
                *probes += 1;
                if outer.slot(mid as usize) < from {
                    self.start = mid + 1;
                } else {
                    hi = mid;
                }
            }
        }
        if self.start >= self.end {
            return false;
        }
        self.select(outer, probes);
        // Once positioned, the outer end is implicit in the selected
        // slot's object ordinal. Reuse this word for the inner POS end.
        // Degree and end now address all its rows without another seek.
        self.end = inner_end as u32;
        true
    }

    fn tail(self) -> std::ops::Range<usize> {
        (self.end - self.weight) as usize..self.end as usize
    }

    fn advance(&mut self, outer: &Relation, probes: &mut u64) -> bool {
        let ordinal = outer.ordinals.at(self.cut as usize);
        self.start += 1;
        if u64::from(self.start) == outer.ends.at(ordinal as usize) {
            return false;
        }
        self.select(outer, probes);
        true
    }
}

// Sifting the existing vector avoids another allocation. Heap construction
// polls between roots. Each individual descent takes at most 29 steps.
fn sift(heap: &mut [Window], mut i: usize) {
    loop {
        let mut child = 2 * i + 1;
        if child >= heap.len() {
            break;
        }
        if child + 1 < heap.len() && heap[child + 1].cut < heap[child].cut {
            child += 1;
        }
        if heap[i].cut <= heap[child].cut {
            break;
        }
        heap.swap(i, child);
        i = child;
    }
}

impl Page<'_> {
    // Pay for a scan of the smaller dictionary after that many misses.
    // Allow another sum of positive posting bit-lengths before merging.
    pub(super) fn gate(&self) -> usize {
        let g = self.outer.objects.n.min(self.inner.objects.n);
        let n = self.outer.len();
        if std::ptr::eq(self.outer, self.inner) || n <= 2 * g {
            return usize::MAX;
        }
        let Some(p) = self.summary else {
            return g;
        };
        let threshold = g + p.positive.bits as usize;
        if n - p.covered <= threshold {
            usize::MAX
        } else {
            threshold
        }
    }

    pub(super) fn cap(&self, limit: usize) -> io::Result<usize> {
        let Some(p) = self.summary else {
            return Ok(limit);
        };
        // Both relations have at most 300M rows on a 64-bit host.
        let left = (p.mass as usize)
            .checked_sub(self.work.skipped)
            .ok_or_else(|| invalid("weighted page past mass"))?;
        check(self.work.rows <= left, "weighted page exceeded mass")?;
        Ok(limit.min(left))
    }

    pub(super) fn frontier(
        &mut self,
        mut from: usize,
        limit: usize,
        heap: &mut Vec<Window>,
        reserve: &mut dyn FnMut(usize) -> bool,
        emit: &mut dyn FnMut(usize, [TermId; 3]),
    ) -> io::Result<bool> {
        let profile = self
            .summary
            .ok_or_else(|| invalid("missing weighted mass"))?;
        let count = profile.positive.count;
        if !self.admit(heap, count, reserve)? {
            return Ok(false);
        }
        heap.clear();
        let outer = self.outer;
        let mut probes = 0;
        let mut seen = 0;
        self.groups(false, |mut w, end| {
            if w.weight > 0 {
                seen += 1;
                if seen <= count && w.seek(outer, from, end, &mut probes) {
                    heap.push(w);
                }
            }
        });
        check(seen == count, "weighted postings changed")?;
        self.work.frontier_labels = heap.len();
        self.work.frontier_slots = probes;
        for i in (0..heap.len() / 2).rev() {
            self.poll(i);
            sift(heap, i);
        }
        while let Some(head) = heap.first_mut() {
            self.poll(self.work.frontier_rows as usize);
            let i = head.cut as usize;
            check(
                i >= from && i < outer.len(),
                "weighted frontier out of order",
            )?;
            self.work.outer += 1;
            self.expand(i, head.tail(), 0, limit, emit)?;
            self.work.frontier_rows += 1;
            if self.work.rows == limit {
                return Ok(true);
            }
            from = i + 1;
            if !head.advance(outer, &mut self.work.frontier_slots) {
                heap.swap_remove(0);
            }
            sift(heap, 0);
        }
        Err(invalid("weighted frontier ended early"))
    }
}
