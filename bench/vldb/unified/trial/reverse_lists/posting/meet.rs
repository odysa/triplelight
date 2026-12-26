//! Each comparison retires a whole fence or intersects the overlapping
//! interval. Remainders start strictly beyond the retired interval, even
//! when one long run straddles many blocks of the other operand.
use super::{Encoding, Fence, Meter, Posting, Work, BLOCK, HEADER};

struct Window<'a> {
    fence: Fence,
    n: usize,
    payload: &'a [u8],
    decoder: Option<Encoding>,
    examined: bool,
}

impl Window<'_> {
    fn dense(&self) -> bool {
        self.fence.last - self.fence.first == (self.n - 1) as u64
    }

    fn at<const MODE: u8>(&mut self, i: usize, w: &mut Work, m: &mut Meter) -> u64 {
        let f = self.fence;
        if i == 0 {
            return f.first;
        }
        if i + 1 == self.n {
            return f.last;
        }
        if self.dense() {
            return f.first + i as u64;
        }
        let encoding = self.decoder.get_or_insert_with(|| {
            let enc = f
                .encoding::<MODE>(self.n, |_, _| self.payload.first().copied())
                .expect("validated block");
            w.read_bytes += u64::from(enc.tag.is_some());
            enc
        });
        m.residual_probes += u64::from(encoding.width != 0);
        w.read_bytes += encoding.width as u64;
        f.first
            + ((i as u64 * encoding.step + encoding.residual(self.payload, i)) << encoding.shift)
    }

    // Lower bound in [0,n]. The upper-bound case uses a strict test
    // instead of hi+1, which is undefined for the largest opaque ID.
    fn rank<const MODE: u8>(&mut self, id: u64, after: bool, w: &mut Work, m: &mut Meter) -> usize {
        if id < self.fence.first || (id == self.fence.first && !after) {
            return 0;
        }
        if id > self.fence.last || (id == self.fence.last && after) {
            return self.n;
        }
        if self.dense() {
            return (id - self.fence.first) as usize + usize::from(after);
        }
        let (mut lo, mut hi) = (0, self.n);
        while lo < hi {
            let mid = (lo + hi) / 2;
            let v = self.at::<MODE>(mid, w, m);
            if v < id || (after && v == id) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        lo
    }
}

struct Matches<'a> {
    count: u64,
    sink: Option<&'a mut dyn FnMut(u64) -> bool>,
}

impl Matches<'_> {
    fn emit(&mut self, id: u64) -> bool {
        self.count += 1;
        self.sink.as_mut().is_none_or(|emit| emit(id))
    }

    fn overlap<'p, const MODE: u8>(
        &mut self,
        a: &mut Window<'p>,
        b: &mut Window<'p>,
        w: &mut Work,
        m: &mut Meter,
    ) -> bool {
        for block in [&mut *a, &mut *b] {
            if !block.examined {
                m.opened_blocks += 1;
                block.examined = true;
            }
        }
        let lo = a.fence.first.max(b.fence.first);
        let hi = a.fence.last.min(b.fence.last);
        if a.dense() || b.dense() {
            // A dense block is fully described by its two endpoints.
            // COUNT can charge just two ranks on the other operand.
            let values = if a.dense() { b } else { a };
            let first = values.rank::<MODE>(lo, false, w, m);
            let limit = values.rank::<MODE>(hi, true, w, m);
            if self.sink.is_none() {
                self.count += (limit - first) as u64;
                return true;
            }
            return (first..limit).all(|i| self.emit(values.at::<MODE>(i, w, m)));
        }
        let mut i = a.rank::<MODE>(lo, false, w, m);
        let mut j = b.rank::<MODE>(lo, false, w, m);
        let mut lhs = a.at::<MODE>(i, w, m);
        let mut rhs = b.at::<MODE>(j, w, m);
        while lhs <= hi && rhs <= hi {
            let (take_a, take_b) = (lhs <= rhs, rhs <= lhs);
            if take_a && take_b && !self.emit(lhs) {
                return false;
            }
            if take_a {
                i += 1;
                if i == a.n {
                    break;
                }
                lhs = a.at::<MODE>(i, w, m);
            }
            if take_b {
                j += 1;
                if j == b.n {
                    break;
                }
                rhs = b.at::<MODE>(j, w, m);
            }
        }
        true
    }
}

impl<const MODE: u8> Posting<MODE> {
    fn window(&self, index: usize, w: &mut Work, m: &mut Meter) -> Option<Window<'_>> {
        let fence = *self.blocks.get(index)?;
        m.block_headers += 1;
        w.read_bytes += HEADER as u64;
        Some(Window {
            n: (self.rows - index * BLOCK).min(BLOCK),
            fence,
            payload: &self.residuals[fence.offset..],
            decoder: None,
            examined: false,
        })
    }

    fn next_window(
        &self,
        index: &mut usize,
        floor: u64,
        w: &mut Work,
        m: &mut Meter,
    ) -> Option<Window<'_>> {
        *index += 1;
        if *index < self.blocks.len() {
            // Try the neighboring block first. A large gap then costs
            // logarithmic fence probes and zero skipped payload bytes.
            let mut below = |f: &Fence| {
                m.fence_probes += 1;
                w.read_bytes += 8;
                f.last < floor
            };
            if below(&self.blocks[*index]) {
                *index += 1;
                *index += self.blocks[*index..].partition_point(below);
            }
        }
        self.window(*index, w, m)
    }

    pub(in super::super) fn meet<'p>(
        &'p self,
        other: &'p Self,
        w: &mut Work,
        m: &mut Meter,
        sink: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        w.read_bytes += 8;
        if std::ptr::eq(self, other) && sink.is_none() {
            return self.rows as u64;
        }
        w.read_bytes += 8;
        let mut matched = Matches { count: 0, sink };
        let (mut i, mut j) = (0, 0);
        let (mut a, mut b) = (self.window(i, w, m), other.window(j, w, m));
        while let (Some(left), Some(right)) = (&mut a, &mut b) {
            let (x, y) = (left.fence, right.fence);
            if x.last >= y.first && y.last >= x.first && !matched.overlap::<MODE>(left, right, w, m)
            {
                break;
            }
            if x.last <= y.last {
                a = self.next_window(&mut i, y.first, w, m);
                if a.is_none() {
                    break;
                }
            }
            if y.last <= x.last {
                b = other.next_window(&mut j, x.first, w, m);
            }
        }
        matched.count
    }
}
