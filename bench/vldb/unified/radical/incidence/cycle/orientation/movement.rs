//! Rewrite disjoint source fields. A mark belongs to its outgoing
//! gap. The same mark may terminate its predecessor's gap without
//! appearing in that predecessor's set of overwritten fields.
use super::{bit, Column, Orientation, Shortcuts, State, Work, STRIDE};
use crate::radical::packed::Scatter;

/// Logical packed reads include the old tag lookup and the read
/// half of each payload overwrite. All other vector traffic counts
/// whole u64 words. Dirty lines are relative to a column-aligned base.
#[derive(Default, Debug)]
pub struct Transition {
    pub gaps: usize,
    pub cycles: usize,
    pub eligible: usize,
    pub switched: usize,
    pub fields: usize,
    pub reads: u64,
    pub writes: u64,
    pub lines: u64,
    pub tag_reads: u64,
    pub tag_writes: u64,
    pub tag_lines: u64,
    pub scratch_reads: u64,
    pub scratch_writes: u64,
    pub scratch: usize,
    pub resident: usize,
    pub peak: usize,
}

/// Exact invalidation count is a property of the whole transition.
/// Unrelated segments can share a physical word or line.
struct Damage {
    dirty: Vec<u64>,
    bytes: u64,
    lines: u64,
}
impl Damage {
    fn new(col: &Column) -> Self {
        Self {
            dirty: vec![0; col.bytes().div_ceil(4096) as usize],
            bytes: 0,
            lines: 0,
        }
    }
    fn record(&mut self, word: usize) {
        let line = word / 8;
        let old = self.dirty[line / 64];
        self.bytes += 8;
        if old & bit(line) == 0 {
            self.dirty[line / 64] = old | bit(line);
            self.lines += 1;
        }
    }
    fn account(self, bill: &mut Transition) {
        bill.lines = self.lines;
        bill.writes = self.bytes;
        bill.scratch += 8 * self.dirty.len();
        bill.scratch_reads += self.bytes;
        bill.scratch_writes += 8 * (self.dirty.len() as u64 + self.lines);
    }
}
pub(super) struct Segment {
    path: [usize; STRIDE + 1],
    len: usize,
}
impl Segment {
    #[cfg(feature = "placement")]
    pub(super) fn terminal(&self) -> usize {
        self.path[self.len]
    }
    pub(super) fn members(&self) -> &[usize] {
        &self.path[..self.len]
    }
    pub(super) fn rewrite(&self, col: &mut Column, w: &mut Work, mut mark_word: impl FnMut(usize)) {
        let a = self.path;
        // A ... B becomes A followed by the reversed interior then B.
        // A == B on a short cycle.
        for (j, &slot) in self.members().iter().enumerate() {
            let i = match j {
                0 => self.len - 1,
                1 => self.len,
                _ => j - 1,
            };
            Scatter::replace(col, slot, a[i], w, &mut mark_word);
        }
    }
}

impl Shortcuts {
    fn owner(&self, col: &Column, slot: usize, w: &mut Work) -> usize {
        if self.mark(slot, w).is_some() {
            return slot;
        }
        self.unmarked_owner(col, slot, w)
    }

    fn unmarked_owner(&self, col: &Column, slot: usize, w: &mut Work) -> usize {
        let mut i = slot;
        for _ in 0..STRIDE {
            i = col.get(i, w) as usize;
            if i == slot {
                // The enclosing pass chooses the minimum of a short cycle.
                return slot;
            }
            if let Some(mask) = self.mark(i, w) {
                return self.anchor(i, mask, w);
            }
        }
        unreachable!("validated gap exceeded its stride")
    }

    pub(super) fn segment(&self, col: &Column, slot: usize, w: &mut Work) -> Segment {
        let owner = self.owner(col, slot, w);
        self.gather(col, owner, w)
    }

    /// Select the gap containing the original edge into `slot`.
    /// A marked target terminates its previous gap. An unmarked
    /// cycle gets a canonical origin even for sparse requests.
    #[cfg(feature = "placement")]
    pub(super) fn destination(&self, col: &Column, slot: usize, w: &mut Work) -> Segment {
        let owner = if let Some(mask) = self.mark(slot, w) {
            self.anchor(slot, mask, w)
        } else {
            self.unmarked_owner(col, slot, w)
        };
        let mut g = self.gather(col, owner, w);
        if g.terminal() == owner {
            let start = (0..g.len).min_by_key(|&i| g.path[i]).unwrap();
            g.path[..g.len].rotate_left(start);
            g.path[g.len] = g.path[0];
        }
        g
    }

    pub(super) fn gather(&self, col: &Column, owner: usize, w: &mut Work) -> Segment {
        let mut path = [0usize; STRIDE + 1];
        path[0] = owner;
        for k in 1..=STRIDE {
            path[k] = col.get(path[k - 1], w) as usize;
            if path[k] == path[0] || self.mark(path[k], w).is_some() {
                return Segment { path, len: k };
            }
        }
        unreachable!("validated gap exceeded its stride")
    }

    pub(in super::super::super) fn orient(
        &self,
        state: &mut State,
        col: &mut Column,
        target: Orientation,
    ) -> Transition {
        self.change(state, col, target, |a| a % 2 == 0)
    }
    pub(super) fn change(
        &self,
        state: &mut State,
        col: &mut Column,
        target: Orientation,
        mut select: impl FnMut(usize) -> bool,
    ) -> Transition {
        let mut w = Work::default();
        let mut b = Transition::default();
        let words = col.len().div_ceil(64);
        let old = state.bytes();
        if target == state.layout {
            b.resident = old;
            b.peak = old;
            return b;
        }
        let mut tags = vec![
            0u64;
            if target == Orientation::Even {
                words
            } else {
                0
            }
        ];
        b.resident = tags.len() * 8;
        b.tag_lines = b.resident.div_ceil(64) as u64;
        b.tag_writes = b.resident as u64;
        let mut seen = vec![0u64; words];
        let mut damage = Damage::new(col);
        for i in 0..col.len() {
            b.scratch_reads += 8;
            if seen[i / 64] & bit(i) != 0 {
                continue;
            }
            let group = self.segment(col, i, &mut w);
            let anchor = group.path[0];
            if anchor == group.path[group.len] {
                b.cycles += 1;
            } else {
                b.gaps += 1;
            }
            let reversed = match target {
                Orientation::Posting => false,
                Orientation::Subject => true,
                Orientation::Even => select(anchor),
            };
            for &x in group.members() {
                debug_assert_eq!(seen[x / 64] & bit(x), 0);
                seen[x / 64] |= bit(x);
                b.scratch_reads += 8;
                b.scratch_writes += 8;
                if reversed && !tags.is_empty() {
                    tags[x / 64] |= bit(x);
                    b.tag_reads += 8;
                    b.tag_writes += 8;
                }
            }
            if group.len > 2 {
                b.eligible += 1;
                if state.reversed(anchor, &mut w) != reversed {
                    group.rewrite(col, &mut w, |word| damage.record(word));
                    b.fields += group.len;
                    b.switched += 1;
                }
            }
        }
        b.scratch = 8 * seen.len();
        b.scratch_writes += b.scratch as u64;
        damage.account(&mut b);
        b.peak = b.resident + old + b.scratch;
        state.layout = target;
        state.directions = tags;
        #[cfg(feature = "directory")]
        {
            state.compact = None;
        }
        b.reads = w.read_bytes;
        b
    }
}
