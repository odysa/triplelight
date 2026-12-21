//! POS after one global inverse of the object planes. SP owners and
//! per-P counting scatter share a single scratch arena. Only the live
//! representation of each P support occupies its prefix during scatter.
use super::{footprint, Sink, Sweep, Work};
use std::sync::OnceLock;

fn members(words: &[u32]) -> impl Iterator<Item = usize> + '_ {
    words.iter().copied().enumerate().flat_map(|(k, mut word)| {
        std::iter::from_fn(move || {
            if word == 0 {
                return None;
            }
            let at = k * 32 + word.trailing_zeros() as usize;
            word &= word - 1;
            Some(at)
        })
    })
}

fn space(groups: usize, subjects: usize, compact: bool) -> usize {
    if !compact {
        groups
    } else if groups == subjects {
        0
    } else {
        groups.min(subjects.div_ceil(32))
    }
}

struct Buckets<'a> {
    offsets: &'a mut [u32],
    live: &'a mut [u32],
    owners: &'a mut [u32],
}

impl Buckets<'_> {
    fn count(&mut self, objects: &[u32], w: &mut Work) {
        // Only touched counters are nonzero. Iterate live bits twice
        // instead of clearing an entire counter array per predicate.
        self.live.fill(0);
        w.buffered += self.offsets.len() as u64;
        for &o in objects {
            let i = o as usize;
            if self.offsets[i] == 0 {
                self.live[i / 32] |= 1 << (i % 32);
            }
            self.offsets[i] += 1;
        }
        let mut next = 0;
        for i in members(self.live) {
            let count = self.offsets[i];
            self.offsets[i] = next;
            next += count;
        }
        debug_assert_eq!(next as usize, objects.len());
        w.sorted += objects.len() as u64;
        w.buffered += objects.len() as u64;
    }

    fn assign(&mut self, s: u32, objects: &[u32]) {
        for &o in objects {
            let place = &mut self.offsets[o as usize];
            self.owners[*place as usize] = s;
            *place += 1;
        }
    }

    fn emit(&mut self, p: u32, w: &mut Work, emit: &mut Sink) -> bool {
        let mut start = 0;
        for o in members(self.live) {
            let end = self.offsets[o] as usize;
            self.offsets[o] = 0;
            for &s in &self.owners[start..end] {
                if !emit([s, p, o as u32], w) {
                    return false;
                }
            }
            start = end;
        }
        true
    }
}

impl Sweep<'_> {
    pub(super) fn try_pos(&self, w: &mut Work, emit: &mut Sink) -> bool {
        static MODE: OnceLock<Option<bool>> = OnceLock::new();
        let mode = *MODE.get_or_init(|| match std::env::var("TL_SUCCINCT_POS").as_deref() {
            Ok("lists") => Some(false),
            Ok("compact") => Some(true),
            _ => None,
        });
        mode.is_some_and(|compact| self.scatter(compact, w, emit))
    }

    /// Return the charged representation sizes first. The scratch
    /// layout has two lifetimes. No row is emitted before admission.
    fn allocate(&self, compact: bool, w: &mut Work) -> Option<(usize, usize)> {
        let n = self.cuts.len();
        let m = self.index.subjects.len();
        let subjects = self.index.domain[0].len();
        let alphabet = self.index.domain[2].len();
        let mut kept = 0;
        let mut largest = 0;
        for p in 0..self.index.domain[1].len() {
            let groups = self.index.p_rows(p, w);
            kept += space(groups.len(), subjects, compact);
            largest = largest.max(self.cuts.expand(groups, w).len());
        }
        let reserve = footprint(m).max(kept + largest + alphabet + alphabet.div_ceil(32));
        (n + reserve <= self.budget).then_some((reserve, kept))
    }

    /// Each SP group has a unique S within P. Completeness is implied
    /// by cardinality; otherwise a bitmap and a list are interchangeable.
    /// The new end never passes the old end, protecting later predicates.
    fn compact(&self, owners: &mut [u32], scratch: &mut [u32], w: &mut Work) -> usize {
        let subjects = self.index.domain[0].len();
        let mut cursor = 0;
        for p in 0..self.index.domain[1].len() {
            let rows = self.index.p_rows(p, w);
            let words = space(rows.len(), subjects, true);
            if words == 0 {
                continue;
            }
            if words == rows.len() {
                if cursor != rows.start {
                    owners.copy_within(rows, cursor);
                    w.buffered += words as u64;
                }
            } else {
                let mask = &mut scratch[..words];
                mask.fill(0);
                for &s in &owners[rows] {
                    mask[s as usize / 32] |= 1 << (s % 32);
                }
                owners[cursor..cursor + words].copy_from_slice(mask);
                w.buffered += 2 * subjects as u64;
            }
            cursor += words;
        }
        cursor
    }

    pub(super) fn scatter(&self, compact: bool, w: &mut Work, emit: &mut Sink) -> bool {
        let Some((reserve, kept)) = self.allocate(compact, w) else {
            return false;
        };
        let n = self.cuts.len();
        let m = self.index.subjects.len();
        let objects = self.objects.restore(n, self.budget, w);
        let mut arena = vec![0; reserve];
        let (owners, tmp) = arena.split_at_mut(m);
        self.owners(owners, tmp, w);
        if compact {
            let used = self.compact(owners, tmp, w);
            debug_assert_eq!(used, kept);
        }
        let alphabet = self.index.domain[2].len();
        let (supports, rest) = arena.split_at_mut(kept);
        let (offsets, rest) = rest.split_at_mut(alphabet);
        offsets.fill(0);
        w.buffered += alphabet as u64;
        let (live, owners) = rest.split_at_mut(alphabet.div_ceil(32));
        let mut buckets = Buckets {
            offsets,
            live,
            owners,
        };
        let mut at = 0;
        for p in 0..self.index.domain[1].len() {
            let rows = self.index.p_rows(p, w);
            let groups = rows.len();
            let words = space(groups, self.index.domain[0].len(), compact);
            let support = &supports[at..at + words];
            at += words;
            let mut set = members(support);
            let mut rank = 0;
            let edges = self.cuts.expand(rows, w);
            let values = &objects[edges.clone()];
            buckets.count(values, w);
            self.cuts.runs(edges, w, |span, _| {
                let s = if words == 0 {
                    rank as u32
                } else if words == groups {
                    support[rank]
                } else {
                    set.next().unwrap() as u32
                };
                buckets.assign(s, &values[span]);
                rank += 1;
                true
            });
            if !buckets.emit(p as u32, w, emit) {
                break;
            }
        }
        true
    }
}
