//! Invert a consecutive PS interval without touching other predicates.
//! Every temporary object label has a spare bit for a packet boundary.
//! Both recursive children write into the opposite plane in source order.
use super::{Bands, Projection, Span, Work};

const FIRST: u32 = 1 << 31;

/// Move one complete child packet. A second packet on the same
/// parent loses its start bit when the two runs are concatenated.
fn transfer(input: &mut &[u32], target: &mut [u32], keep: bool) -> usize {
    debug_assert_ne!(input[0] & FIRST, 0);
    let mut len = 1;
    while len < input.len() && input[len] & FIRST == 0 {
        len += 1;
    }
    target[0] = if keep { input[0] } else { input[0] & !FIRST };
    target[1..len].copy_from_slice(&input[1..len]);
    *input = &input[len..];
    len
}

impl Projection<'_> {
    fn gather(
        &self,
        (depth, base): (usize, u32),
        rows: Span,
        out: &mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) -> usize {
        debug_assert!(!rows.is_empty());
        let Some(level) = self.tree.levels.get(depth) else {
            let remaining = self.tree.suffix;
            if remaining == 0 {
                out[..rows.len()].fill(base | FIRST);
                w.buffered += rows.len() as u64;
                return rows.len();
            }
            let edges = self.packets.expand(rows.clone(), w);
            let n = edges.len();
            self.suffix.decode_window(
                edges.clone(),
                remaining,
                base,
                &mut out[..n],
                &mut tmp[..n],
                w,
            );
            self.packets.runs(edges, w, |relative, _| {
                out[relative.start] |= FIRST;
                true
            });
            w.buffered += rows.len() as u64;
            return n;
        };
        let left = level.child(&rows, false, w);
        let right = level.child(&rows, true, w);
        let bit = 1 << (self.tree.levels.len() + self.tree.suffix - depth - 1);
        if right.is_empty() {
            return self.gather((depth + 1, base), left, out, tmp, w);
        }
        if left.is_empty() {
            return self.gather((depth + 1, base | bit), right, out, tmp, w);
        }
        let mid = self.gather((depth + 1, base), left, tmp, out, w);
        let size = mid
            + self.gather(
                (depth + 1, base | bit),
                right,
                &mut tmp[mid..],
                &mut out[mid..],
                w,
            );
        let (mut a, mut b) = tmp[..size].split_at(mid);
        let mut at = 0;
        level.digits::<false>(rows, w, |_, l, r| {
            if l {
                at += transfer(&mut a, &mut out[at..], true);
            }
            if r {
                at += transfer(&mut b, &mut out[at..], !l);
            }
        });
        debug_assert!(a.is_empty() && b.is_empty());
        debug_assert_eq!(at, size);
        w.buffered += size as u64;
        size
    }
}

impl Bands {
    /// Emit PS ordinals relative to this interval, plus object codes.
    /// The marker is private and never consumes a bit of a stored ID.
    pub(in super::super::super) fn marked_window<'a>(
        &self,
        rows: Span,
        out: &'a mut [u32],
        tmp: &mut [u32],
        w: &mut Work,
    ) -> impl Iterator<Item = (usize, u32)> + 'a {
        debug_assert_eq!(out.len(), tmp.len());
        let used = self.branch().unwrap().gather((0, 0), rows, out, tmp, w);
        debug_assert_eq!(used, out.len());
        let mut next = 0;
        out.iter().map(move |&word| {
            next += usize::from(word & FIRST != 0);
            (next - 1, word & !FIRST)
        })
    }
}
#[cfg(test)]
mod tests {
    use super::{transfer, FIRST};

    #[test]
    fn boundary_bit_keeps_the_largest_object_ordinal() {
        let top = FIRST - 1;
        let mut left = &[FIRST, 1, FIRST | 5][..];
        let mut right = &[FIRST | top, FIRST | 6, top][..];
        let mut dst = [0; 6];
        let mut n = transfer(&mut left, &mut dst, true);
        n += transfer(&mut right, &mut dst[n..], false);
        n += transfer(&mut left, &mut dst[n..], true);
        n += transfer(&mut right, &mut dst[n..], false);
        assert_eq!(n, dst.len());
        assert!(left.is_empty() && right.is_empty());
        assert_eq!(dst, [FIRST, 1, top, FIRST | 5, 6, top]);
    }
}
