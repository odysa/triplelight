//! Invert a consecutive PS interval without touching other predicates.
//! Every temporary object label has a spare bit for a packet boundary.
//! Both recursive children write into the opposite plane in source order.
use super::{Bands, Level, Projection, Span, Work};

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
        path: &mut [u64],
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
            let edges = self.axis().expand(rows.clone(), w);
            let n = edges.len();
            if let Some(clip) = self.clip() {
                clip.gather(edges.clone(), &mut out[..n], &mut tmp[..n], path, w);
                for x in &mut out[..n] {
                    *x += base;
                }
                w.buffered += n as u64;
            } else {
                debug_assert_eq!(remaining, self.suffix.remaining());
                self.suffix
                    .read_packet(edges.clone(), base, &mut out[..n], &mut tmp[..n], path, w);
            }
            if self.packets.len() == 0 {
                for code in &mut out[..n] {
                    *code |= FIRST;
                }
            } else {
                self.packets.runs(edges, w, |relative, _| {
                    out[relative.start] |= FIRST;
                    true
                });
            }
            w.buffered += rows.len() as u64;
            return n;
        };
        let left = level.child(&rows, false, w);
        let right = level.child(&rows, true, w);
        let bit = (self.unit() << (self.tree.levels.len() - depth - 1)) as u32;
        if right.is_empty() {
            return self.gather((depth + 1, base), left, out, tmp, path, w);
        }
        if left.is_empty() {
            return self.gather((depth + 1, base + bit), right, out, tmp, path, w);
        }
        let mid = self.gather((depth + 1, base), left, tmp, out, path, w);
        let size = mid
            + self.gather(
                (depth + 1, base + bit),
                right,
                &mut tmp[mid..],
                &mut out[mid..],
                path,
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
        let used = self
            .branch()
            .unwrap()
            .gather((0, 0), rows, out, tmp, &mut [], w);
        debug_assert_eq!(used, out.len());
        let mut next = 0;
        out.iter().map(move |&word| {
            next += usize::from(word & FIRST != 0);
            (next - 1, word & !FIRST)
        })
    }
}

// One guarded unit covers either four child endpoints, two delimiter
// selects, or a flat cut, owner and cut. For <= u32::MAX edges a rank
// reads at most three words and a packed select at most 28. A trit
// endpoint uses at most two ranks. See the A68 derivation in the paper.
const GUARD: u64 = 512;

fn affordable(w: &Work, ceiling: u64) -> bool {
    ceiling.saturating_sub(w.read_bytes) >= GUARD
}

/// The held control buys the same scratch, but uses the recursive
/// reader. Sweep changes decoding alone. Priced also tightens admission.
#[derive(Clone, Copy, Default, PartialEq, Eq, Debug)]
pub(in super::super) enum Walk {
    #[default]
    Recursive,
    Held,
    Sweep,
    Priced,
}

impl Walk {
    pub(in super::super) fn requested() -> Self {
        match std::env::var("TL_SUCCINCT_PACKET").as_deref() {
            Ok("held") => Self::Held,
            Ok("sweep") => Self::Sweep,
            Ok("priced") => Self::Priced,
            _ => Self::Recursive,
        }
    }

    fn active(self) -> bool {
        matches!(self, Self::Sweep | Self::Priced)
    }

    fn levels(self, index: &Bands) -> usize {
        if self == Self::Recursive {
            0
        } else {
            index.labels.remaining()
        }
    }

    pub(in super::super) fn bytes(self, index: &Bands, n: usize) -> usize {
        8 * (n + n.div_ceil(64) * self.levels(index))
    }

    /// Complete 64-label bands each consume one decision word per
    /// level. Any nonempty remainder requires one more such set.
    pub(in super::super) fn capacity(self, index: &Bands, bytes: usize) -> usize {
        let words = bytes / 8;
        let b = self.levels(index);
        64 * (words / (64 + b)) + (words % (64 + b)).saturating_sub(b)
    }

    /// At depth d the k positions occupy at most 2^d intervals. Old
    /// recursion buys at most 192 extra bytes per such interval. A
    /// monotone sweep buys at most two boundary and two gap words.
    pub(super) fn bound(self, k: usize, levels: usize, n: usize, tail: Option<usize>) -> u64 {
        if k == 0 {
            return 0;
        }
        let k = k as u64;
        let markers = 8 * (1 + k.div_ceil(64));
        let (overhead, limit) = if self == Self::Priced {
            (32u64, (24 * k).min(8 * n.div_ceil(64) as u64))
        } else {
            (192u64, 24 * k)
        };
        let layers = (0..levels).map(|d| limit.min((overhead << d) + k / 8));
        let last = tail.map_or(0, |m| {
            if self == Self::Priced {
                8 * k.min(m.div_ceil(64) as u64)
            } else {
                8 * k
            }
        });
        markers + layers.sum::<u64>() + last
    }
}

impl Level {
    /// A trit board reads two unaligned slices and a rank. Unary
    /// child runs get no charge because gather bypasses the board.
    pub(super) fn merge_bound(&self, groups: usize) -> u64 {
        let word = match self {
            Self::Both(_) => 0,
            Self::Choice(_) => 16,
            Self::Branch(_, _) => 32,
            Self::Ternary(_) => 56,
        };
        word * groups.div_ceil(64) as u64
    }
}

/// Price a prefix of complete retained rows. Parent packets sent to
/// either child still contain one or more edges there. Reserve that
/// lower bound for the sibling before descending, so an oversized
/// high-degree row cannot force a full mass walk.
impl Projection<'_> {
    fn capped<const PREPAY: bool>(
        &self,
        depth: usize,
        rows: Span,
        cap: usize,
        ceiling: u64,
        walk: Walk,
        w: &mut Work,
    ) -> Option<(usize, u64)> {
        if rows.is_empty() {
            return Some((0, 0));
        }
        if rows.len() > cap || !affordable(w, ceiling) {
            return None;
        }
        let Some(level) = self.tree.levels.get(depth) else {
            let n = if self.tree.suffix == 0 {
                rows.len()
            } else {
                self.axis().expand(rows, w).len()
            };
            return (n <= cap).then(|| {
                (
                    n,
                    if PREPAY {
                        walk.bound(
                            n,
                            self.suffix.remaining(),
                            self.tree.edges,
                            self.clip().map(|c| c.last_len()),
                        )
                    } else {
                        0
                    },
                )
            });
        };
        let a = level.child(&rows, false, w);
        let b = level.child(&rows, true, w);
        let extra = if PREPAY && !a.is_empty() && !b.is_empty() {
            level.merge_bound(rows.len())
        } else {
            0
        };
        let (left, x) =
            self.capped::<PREPAY>(depth + 1, a, cap.checked_sub(b.len())?, ceiling, walk, w)?;
        let (right, y) = self.capped::<PREPAY>(depth + 1, b, cap - left, ceiling, walk, w)?;
        Some((left + right, x + y + extra))
    }
}

#[derive(Default)]
pub(in super::super) struct Packet {
    codes: Vec<u32>,
    start: usize,
}

impl Packet {
    pub(in super::super) fn empty(&self) -> bool {
        self.start == self.codes.len()
    }

    pub(in super::super) fn bytes(&self) -> usize {
        self.codes.capacity() * 4
    }

    /// Move exactly one marked group to the caller, leaving the
    /// next marker in place irrespective of previous group degree.
    fn next_span(&mut self) -> Span {
        let begin = self.start;
        debug_assert!(self.codes[begin] & FIRST != 0);
        self.start += 1;
        while self.start < self.codes.len() && self.codes[self.start] & FIRST == 0 {
            self.start += 1;
        }
        begin..self.start
    }

    pub(in super::super) fn group(&mut self) -> impl ExactSizeIterator<Item = usize> + '_ {
        let span = self.next_span();
        self.codes[span].iter().map(|v| (v & !FIRST) as usize)
    }

    pub(in super::super) fn report_group(&mut self, w: &mut Work) -> &[u32] {
        let span = self.next_span();
        self.codes[span.start] &= !FIRST;
        w.buffered += 1;
        &self.codes[span]
    }
}

impl Bands {
    #[cfg(test)]
    pub(in super::super::super) fn unsigned_packet_sort(&self, loaded: u64) -> u64 {
        if Walk::requested().active() && self.labels.remaining() > 0 {
            loaded
        } else {
            0
        }
    }

    /// Each scalar suffix route must read its data word and directory
    /// sample at each level. High projection levels provide no credit.
    pub(in super::super) fn scalar_floor(&self, bits: usize) -> u64 {
        if let Some(clip) = self.clip() {
            // Singleton prefixes avoid the terminal word entirely.
            return if clip.gathers() {
                (bits - 1) as u64 * 16
            } else {
                0
            };
        }
        if let Some(tree) = self.branch() {
            if let Some(clip) = tree.clip() {
                return if clip.gathers() {
                    (tree.tree.suffix - 1) as u64 * 16
                } else {
                    0
                };
            }
            return tree.tree.suffix as u64 * 16;
        }
        bits as u64 * 16
    }

    /// Both arguments use logical PS group ordinals. A flat matrix
    /// has exact edge cuts. A branch may return a shorter safe prefix.
    pub(in super::super) fn fit_packet<const PREPAY: bool>(
        &self,
        mut rows: Span,
        capacity: usize,
        ceiling: u64,
        walk: Walk,
        w: &mut Work,
    ) -> Option<(Span, usize, u64)> {
        if !affordable(w, ceiling) {
            return None;
        }
        let first = rows.start;
        let mut groups = rows.len().min(capacity);
        if let Some(tree) = self.branch() {
            if tree.clip().is_some_and(|clip| !clip.gathers()) {
                return None;
            }
            while groups != 0 && affordable(w, ceiling) {
                rows.end = first + groups;
                let start = w.read_bytes;
                if let Some((n, upper)) =
                    tree.capped::<PREPAY>(0, rows.clone(), capacity, ceiling, walk, w)
                {
                    // Cut endpoints in the successful walk are read again
                    // in exactly the same order during packet gathering.
                    return Some((rows, n, upper + (w.read_bytes - start)));
                }
                groups /= 2;
            }
            return None;
        }
        if !self.clip().is_some_and(|c| c.gathers()) {
            self.flat()?;
        }
        if groups == 0 {
            return None;
        }
        let start = w.read_bytes;
        let first_edge = self.starts.cut(first, w);
        let exclusive = first_edge.saturating_add(capacity);
        if exclusive < self.starts.len() {
            rows.end = rows.end.min(self.starts.owner(exclusive, w));
        }
        if rows.is_empty() {
            return None;
        }
        let n = self.starts.cut(rows.end, w) - first_edge;
        let guard = if PREPAY {
            let labels = walk.bound(
                n,
                self.labels.remaining(),
                self.edges(),
                self.clip().map(|c| c.last_len()),
            );
            labels + (w.read_bytes - start)
        } else {
            0
        };
        Some((rows, n, guard))
    }

    pub(in super::super) fn load_packet(
        &self,
        rows: Span,
        n: usize,
        walk: Walk,
        w: &mut Work,
    ) -> Packet {
        let mut codes = vec![0; n];
        let mut tmp = vec![0; n];
        let mut decisions = vec![0u64; n.div_ceil(64) * walk.levels(self)];
        w.buffered += decisions.len() as u64;
        let path = if walk.active() {
            &mut decisions[..]
        } else {
            &mut []
        };
        if let Some(tree) = self.branch() {
            let used = tree.gather((0, 0), rows, &mut codes, &mut tmp, path, w);
            debug_assert_eq!(used, n);
        } else {
            let range = self.starts.expand(rows.clone(), w);
            if let Some(clip) = self.clip() {
                clip.gather(range.clone(), &mut codes, &mut tmp, path, w)
            } else {
                self.flat()
                    .unwrap()
                    .read_packet(range.clone(), 0, &mut codes, &mut tmp, path, w);
            }
            self.starts.runs(range, w, |r, _| {
                codes[r.start] |= FIRST;
                true
            });
            w.buffered += rows.len() as u64;
        }
        Packet { codes, start: 0 }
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
