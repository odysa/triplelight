//! Stable passage of compact payloads through a matrix. A window denotes
//! positions at the current level, independently of the payload offsets.
mod fan;
mod routes;
mod walk;
use super::{inspect, Bits, Matrix, Span};
use crate::contract::Work;
use routes::Route;

type Leaf<'a, T = u32> = dyn FnMut(u32, &mut [T], &mut Work) -> bool + 'a;
type Positioned<'a, T = u32> = dyn FnMut(u32, usize, &mut [T], &mut Work) -> bool + 'a;

impl Bits {
    /// Visit the complete runs in a delimiter-aligned span, returning
    /// offsets relative to the window. No search per boundary.
    pub(in super::super) fn runs(
        &self,
        r: Span,
        w: &mut Work,
        mut visit: impl FnMut(Span, &mut Work) -> bool,
    ) -> bool {
        if r.is_empty() {
            return true;
        }
        let mut first = 0;
        for i in r.start / 64..r.end.div_ceil(64) {
            let mut word = inspect(&self.words, i, w);
            if i == r.start / 64 {
                word &= u64::MAX << (r.start % 64);
                word &= word - 1;
            }
            if r.end / 64 == i {
                word &= (1 << (r.end % 64)) - 1;
            }
            while word != 0 {
                let end = 64 * i + word.trailing_zeros() as usize - r.start;
                if !visit(first..end, w) {
                    return false;
                }
                first = end;
                word &= word - 1;
            }
        }
        visit(first..r.len(), w)
    }

    /// Enumerate this level in forward or reverse order, inspecting each
    /// overlapping machine word once. The index passed to step is local.
    #[inline]
    fn digits<const REVERSE: bool>(
        &self,
        r: Span,
        w: &mut Work,
        mut step: impl FnMut(usize, usize),
    ) {
        if REVERSE {
            let mut i = r.end;
            while i > r.start {
                let block = (i - 1) / 64;
                let floor = r.start.max(64 * block);
                let mut word = inspect(&self.words, block, w) << (63 - ((i - 1) % 64));
                while i > floor {
                    i -= 1;
                    step(i - r.start, (word >> 63) as usize);
                    word <<= 1;
                }
            }
        } else {
            let mut i = r.start;
            while i < r.end {
                let block = i / 64;
                let end = r.end.min(64 * (block + 1));
                let mut word = inspect(&self.words, block, w) >> (i % 64);
                while i < end {
                    step(i - r.start, (word & 1) as usize);
                    i += 1;
                    word >>= 1;
                }
            }
        }
    }

    /// If both halves fit, scatter directly into the opposite plane.
    /// Otherwise evacuate only the smaller side, compacting the majority
    /// toward the already visited side, then append the evacuated values.
    /// Returns true iff the output plane switched.
    fn stable<T: Copy>(
        &self,
        r: Span,
        zeros: usize,
        tags: &mut [T],
        tmp: &mut [T],
        w: &mut Work,
    ) -> bool {
        let n = tags.len();
        let ones = n - zeros;
        if zeros == 0 || ones == 0 {
            return false;
        }
        w.buffered += n as u64;
        if tmp.len() >= n {
            if n >= 64 {
                match Route::configured() {
                    Route::Twin | Route::Both => {
                        self.direct_scatter(r, zeros, tags, tmp, w);
                        return true;
                    }
                    Route::Byte | Route::ByteNarrow | Route::Fan => {
                        self.byte_scatter(r, zeros, tags, tmp, w);
                        return true;
                    }
                    _ => {}
                }
            }
            let mut next = [0, zeros];
            self.digits::<false>(r, w, |i, b| {
                tmp[next[b]] = tags[i];
                next[b] += 1;
            });
            return true;
        }
        static PAIR: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
        if n >= 64
            && tmp.len() > zeros.min(ones)
            && *PAIR.get_or_init(|| std::env::var("TL_SUCCINCT_SPILL").as_deref() == Ok("pair"))
        {
            self.paired(r, zeros, tags, tmp, w);
            return false;
        }
        if ones <= zeros {
            let mut k = 0;
            self.digits::<false>(r, w, |i, b| {
                if b == 0 {
                    tags[i - k] = tags[i];
                } else {
                    tmp[k] = tags[i];
                    k += 1;
                }
            });
            tags[zeros..].copy_from_slice(&tmp[..ones]);
            w.buffered += ones as u64;
        } else {
            let mut k = zeros;
            self.digits::<true>(r, w, |i, b| {
                if b == 0 {
                    k -= 1;
                    tmp[k] = tags[i];
                } else {
                    tags[i + zeros - k] = tags[i];
                }
            });
            tags[..zeros].copy_from_slice(&tmp[..zeros]);
            w.buffered += zeros as u64;
        }
        false
    }

    /// Speculatively copy to both candidate destinations and advance
    /// only the chosen one. The other remains the first free location.
    /// One guard slot in the short plane keeps the write valid when
    /// the minority ends first. Every speculative copy is charged.
    fn paired<T: Copy>(&self, r: Span, zeros: usize, tags: &mut [T], tmp: &mut [T], w: &mut Work) {
        let n = tags.len();
        let ones = n - zeros;
        w.buffered += (n + zeros.min(ones)) as u64;
        if ones <= zeros {
            let mut count = 0;
            self.digits::<false>(r, w, |i, b| {
                let v = tags[i];
                tags[i - count] = v;
                tmp[count] = v;
                count += b;
            });
            tags[zeros..].copy_from_slice(&tmp[..ones]);
        } else {
            let mut left = zeros;
            self.digits::<true>(r, w, |i, b| {
                let v = tags[i];
                tags[i + zeros - left] = v;
                tmp[left] = v;
                left -= 1 - b;
            });
            tags[..zeros].copy_from_slice(&tmp[1..=zeros]);
        }
    }

    /// Undo a stable partition while OR-ing the current digit. The
    /// unbuffered stream moves away from the unread region.
    pub(super) fn merge<
        T: Copy + From<u8> + std::ops::BitOr<Output = T> + std::ops::Shl<usize, Output = T>,
    >(
        &self,
        values: &mut [T],
        tmp: &mut [T],
        shift: usize,
        w: &mut Work,
    ) {
        let zeros = self.n - self.ones;
        if self.ones == 0 {
            return;
        }
        w.buffered += self.n as u64;
        if self.ones <= zeros {
            tmp[..self.ones].copy_from_slice(&values[zeros..]);
            w.buffered += self.ones as u64;
            let mut at = [zeros, self.ones];
            self.digits::<true>(0..self.n, w, |i, b| {
                at[b] -= 1;
                values[i] = if b == 0 {
                    values[at[0]]
                } else {
                    tmp[at[1]] | (T::from(1) << shift)
                };
            });
        } else {
            tmp[..zeros].copy_from_slice(&values[..zeros]);
            w.buffered += zeros as u64;
            let mut at = [0, zeros];
            self.digits::<false>(0..self.n, w, |i, b| {
                values[i] = if b == 0 {
                    tmp[at[0]]
                } else {
                    values[at[1]] | (T::from(1) << shift)
                };
                at[b] += 1;
            });
        }
    }
}

impl Matrix {
    /// Return the SP owners in terminal PS order. Assignment to the PS
    /// permutation counts as one radix sort, including every input row.
    pub(in super::super) fn reorder(&self, tags: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        debug_assert!(self.lsd);
        let n = tags.len();
        let mut switched = false;
        if !self.layers.is_empty() {
            w.sorted += n as u64;
        }
        for layer in self.lower() {
            let z = n - layer.ones;
            let flip = if switched {
                layer.stable(0..n, z, &mut tmp[..n], tags, w)
            } else {
                layer.stable(0..n, z, tags, tmp, w)
            };
            switched ^= flip;
        }
        if switched {
            tags.copy_from_slice(&tmp[..n]);
            w.buffered += n as u64;
        }
        if let Some(f) = self.fold() {
            let active = &mut tags[f.region()];
            let mut switched = false;
            for layer in &self.layers[self.lower().len()..] {
                let flip = if switched {
                    layer.stable(
                        0..layer.n,
                        layer.n - layer.ones,
                        &mut tmp[..layer.n],
                        active,
                        w,
                    )
                } else {
                    layer.stable(0..layer.n, layer.n - layer.ones, active, tmp, w)
                };
                switched ^= flip;
            }
            if switched {
                active.copy_from_slice(&tmp[..active.len()]);
                w.buffered += active.len() as u64;
            }
        }
    }

    /// Space-bounded inverse for subject- and predicate-first scans.
    pub(in super::super) fn restore(&self, n: usize, budget: usize, w: &mut Work) -> Vec<u32> {
        if matches!(
            Route::configured(),
            Route::Narrow | Route::Both | Route::ByteNarrow | Route::Fan
        ) {
            return self.narrow(n, w);
        }
        if 2 * n <= budget {
            return self.unpack(n, w);
        }
        self.restore_unpacked(n, w)
    }

    fn restore_unpacked(&self, n: usize, w: &mut Work) -> Vec<u32> {
        let mut values = vec![0; n];
        let mut tmp = vec![0; n / 2];
        self.restore_into(&mut values, &mut tmp, w);
        values
    }

    /// Restore into a zeroed slice that can be part of a larger allocation.
    pub(in super::super) fn restore_into(&self, values: &mut [u32], tmp: &mut [u32], w: &mut Work) {
        w.buffered += values.len() as u64;
        self.seed(values, tmp, w, |x| x as u32);
        for (d, layer) in self.lower().iter().enumerate().rev() {
            layer.merge(values, tmp, self.shift(d), w);
        }
        self.close(values, w, |x| x as u32);
    }

    pub(in super::super) fn carry_suffix<T: Copy>(
        &self,
        window: (usize, u32),
        r: Span,
        tags: &mut [T],
        tmp: &mut [T],
        w: &mut Work,
        emit: &mut Leaf<'_, T>,
    ) -> bool {
        let (remaining, base) = window;
        if remaining > 0 {
            w.sorted += r.len() as u64;
        }
        let prefix = (base as u64 >> remaining) as u32;
        descend(
            &self.layers[self.layers.len() - remaining..],
            r,
            prefix,
            tags,
            tmp,
            w,
            &mut |code, _, tags, w| emit(code, tags, w),
        )
    }

    /// Lower LSD planes address the whole support. Higher folded
    /// planes address only the pivot interval. A whole low-prefix
    /// group is either inside that interval or already terminal.
    pub(in super::super) fn owner_step(
        &self,
        depth: usize,
        rows: &Span,
        w: &mut Work,
    ) -> Option<(&Bits, usize, [Span; 2])> {
        debug_assert!(self.lsd);
        let plane = self.layers.get(depth)?;
        let offset = self
            .fold()
            .map_or(0, |fold| fold.plane(depth, plane.len()).start);
        if rows.end <= offset || rows.start >= offset + plane.len() {
            return None;
        }
        debug_assert!(rows.start >= offset && rows.end <= offset + plane.len());
        let local = rows.start - offset..rows.end - offset;
        let children = plane
            .split(local, w)
            .map(|span| span.start + offset..span.end + offset);
        Some((plane, rows.start - offset, children))
    }

    /// Count each terminal range with one descent through the
    /// occupied low-bit prefixes. The leaf order does not matter.
    pub(in super::super) fn owner_intervals(
        &self,
        rows: Span,
        w: &mut Work,
        mut visit: impl FnMut(Span),
    ) {
        fn count(
            matrix: &Matrix,
            depth: usize,
            rows: Span,
            w: &mut Work,
            visit: &mut impl FnMut(Span),
        ) {
            if let Some((_, _, children)) = matrix.owner_step(depth, &rows, w) {
                for span in children {
                    if !span.is_empty() {
                        count(matrix, depth + 1, span, w, visit);
                    }
                }
            } else {
                visit(rows);
            }
        }
        count(self, 0, rows, w, &mut visit);
    }

    /// Expose exactly the next stable digit and its two adjacent cuts.
    pub(in super::super) fn divide(
        &self,
        depth: usize,
        r: Span,
        w: &mut Work,
    ) -> (&Bits, [Span; 2]) {
        let plane = &self.layers[depth];
        (plane, plane.split(r, w))
    }

    /// The caller already paid for the leading radix passes. Preserve
    /// each terminal coordinate for a possible clipped low digit.
    pub(in super::super) fn carry_at(
        &self,
        prefix: (usize, u32),
        r: Span,
        arena: &mut [u32],
        w: &mut Work,
        emit: &mut Positioned,
    ) -> bool {
        let (depth, label) = prefix;
        let (tags, tmp) = arena.split_at_mut(r.len());
        debug_assert!(tmp.len() >= tags.len() / 2);
        descend(&self.layers[depth..], r, label, tags, tmp, w, emit)
    }

    /// Arrive at terminal runs in numeric label order. A terminal run
    /// retains the source order of its payload labels.
    pub(in super::super) fn carry(
        &self,
        r: Span,
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        emit: &mut Leaf,
    ) -> bool {
        debug_assert!(!self.lsd);
        debug_assert_eq!(tags.len(), r.len());
        debug_assert!(tmp.len() >= tags.len() / 2);
        if !self.layers.is_empty() {
            w.sorted += r.len() as u64;
        }
        self.carry_tail(r, tags, tmp, w, emit)
    }

    /// Continue an already charged radix traversal in numeric symbol order.
    pub(in super::super) fn carry_tail(
        &self,
        r: Span,
        tags: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
        emit: &mut Leaf,
    ) -> bool {
        descend(&self.layers, r, 0, tags, tmp, w, &mut |code, _, tags, w| {
            emit(code, tags, w)
        })
    }
}

fn descend<T: Copy>(
    layers: &[Bits],
    r: Span,
    label: u32,
    tags: &mut [T],
    tmp: &mut [T],
    w: &mut Work,
    emit: &mut Positioned<'_, T>,
) -> bool {
    if r.is_empty() {
        return true;
    }
    let Some((head, rest)) = layers.split_first() else {
        return emit(label, r.start, tags, w);
    };
    if tags.len() == 1 {
        let mut i = r.start;
        let mut code = label;
        for layer in layers {
            let (b, j) = layer.forward(i, w);
            code = (code << 1) | b as u32;
            i = j;
        }
        return emit(code, i, tags, w);
    }
    let [zero, one] = head.split(r.clone(), w);
    let k = zero.len();
    if head.stable(r, k, tags, tmp, w) {
        let (a, b) = tmp[..tags.len()].split_at_mut(k);
        // Each child can reuse the entire dead input as scratch.
        descend(rest, zero, label << 1, a, tags, w, emit)
            && descend(rest, one, label << 1 | 1, b, tags, w, emit)
    } else {
        let (a, b) = tags.split_at_mut(k);
        descend(rest, zero, label << 1, a, tmp, w, emit)
            && descend(rest, one, label << 1 | 1, b, tmp, w, emit)
    }
}
