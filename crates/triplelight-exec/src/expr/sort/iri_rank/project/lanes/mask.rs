//! When the leading ORDER BY fields determine the whole outer key,
//! sorting the factors suffices. Permute each reachability mask into
//! inner lexical order, then emit the bag without sorting its products.
use super::super::super::checked_sort;
use super::{Groups, WIDTH};
use crate::TermId;

fn lane(key: u64, k: usize) -> u16 {
    (key >> (k * 16)) as u16
}

fn shape(side: &Groups, width: usize, poll: &impl Fn()) -> Option<(u8, u8)> {
    let first = *side.packed.first()?;
    let mut bound = 0;
    let mut change = 0;
    for k in 0..width {
        if lane(first, k) != 0 {
            bound |= 1 << k;
        }
    }
    for (i, &key) in side.packed.iter().enumerate() {
        if i.is_multiple_of(2048) {
            poll();
        }
        for k in 0..width {
            if (lane(key, k) != 0) != (bound & (1 << k) != 0) {
                return None;
            }
            if lane(key, k) != lane(first, k) {
                change |= 1 << k;
            }
        }
    }
    Some((bound, change))
}

struct Layout {
    transpose: bool,
    cut: usize,
}

impl Layout {
    fn read(left: &Groups, right: &Groups, width: usize, poll: &impl Fn()) -> Option<Self> {
        let (a, x) = shape(left, width, poll)?;
        let (b, y) = shape(right, width, poll)?;
        if a | b != (1 << width) - 1 || (a & b) & (x | y) != 0 {
            return None;
        }
        for k in 0..width {
            if (a & b) & (1 << k) != 0 && lane(left.packed[0], k) != lane(right.packed[0], k) {
                return None;
            }
        }
        let transpose = match x.trailing_zeros().cmp(&y.trailing_zeros()) {
            std::cmp::Ordering::Greater => true,
            std::cmp::Ordering::Less => false,
            std::cmp::Ordering::Equal => left.packed.len() < right.packed.len(),
        };
        let boundary = if transpose { x } else { y };
        Some(Self {
            transpose,
            cut: width.min(boundary.trailing_zeros() as usize),
        })
    }
}

#[derive(Default)]
pub(super) struct Matches {
    // Each value is indexed by the original goal group. The bit number
    // is a group ordinal in the smaller oriented endpoint set.
    incident: Vec<u128>,
}
impl Matches {
    pub fn hit(&mut self, i: usize, j: usize) -> Option<()> {
        if i >= 128 {
            return None;
        }
        if j >= self.incident.len() {
            self.incident
                .try_reserve(j + 1 - self.incident.len())
                .ok()?;
            self.incident.resize(j + 1, 0);
        }
        let bit = 1u128 << i;
        if self.incident[j] & bit != 0 {
            return None;
        }
        self.incident[j] |= bit;
        Some(())
    }

    fn masks(
        &self,
        groups: usize,
        flip: bool,
        order: &[Entry],
        poll: &impl Fn(),
    ) -> Option<Vec<u128>> {
        // One word can scatter up to 128 positions per iteration.
        const WORDS_PER_POLL: usize = 2048 / u128::BITS as usize;
        let mut out = Vec::new();
        out.try_reserve_exact(groups).ok()?;
        out.resize(groups, 0u128);
        if flip {
            let mut positions = [0u128; 128];
            for (j, item) in order.iter().enumerate() {
                *positions.get_mut(item.group)? |= 1u128 << j;
            }
            for (j, &word) in self.incident.iter().enumerate() {
                if j.is_multiple_of(WORDS_PER_POLL) {
                    poll()
                }
                for i in Bits(word) {
                    out[j] |= positions[i];
                }
            }
        } else {
            for (j, item) in order.iter().enumerate() {
                if j.is_multiple_of(WORDS_PER_POLL) {
                    poll();
                }
                for i in Bits(self.incident[item.group]) {
                    out[i] |= 1u128 << j;
                }
            }
        }
        Some(out)
    }
}

struct Bits(u128);
impl Iterator for Bits {
    type Item = usize;
    fn next(&mut self) -> Option<usize> {
        if self.0 == 0 {
            return None;
        }
        let i = self.0.trailing_zeros() as usize;
        self.0 &= self.0 - 1;
        Some(i)
    }
}

#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Entry {
    rank: u64,
    key: u64,
    group: usize,
}

// The prefix has to determine both the complete outer key and its mask.
// Discover and validate a run together so even a single long tie polls.
fn run_length(entries: &[Entry], enabled: &[u128], poll: &impl Fn()) -> Option<usize> {
    let (first, tail) = entries.split_first()?;
    let mut len = 1usize;
    for next in tail {
        if first.rank != next.rank {
            break;
        }
        if len.is_multiple_of(2048) {
            poll();
        }
        if first.key != next.key || enabled[first.group] != enabled[next.group] {
            return None;
        }
        len += 1;
    }
    Some(len)
}

fn sorted(
    rows: &Groups,
    keys: &[(usize, bool)],
    ranks: &[u16],
    poll: &impl Fn(),
) -> Option<Vec<Entry>> {
    let mut entries = Vec::new();
    entries.try_reserve_exact(rows.packed.len()).ok()?;
    for (group, &(start, end)) in rows.ranges.iter().enumerate() {
        if group.is_multiple_of(2048) {
            poll()
        }
        for &key in &rows.packed[start..end] {
            if entries.len().is_multiple_of(2048) {
                poll()
            }
            let mut rank = 0u64;
            for (i, &(_, desc)) in keys.iter().enumerate() {
                rank <<= 16;
                if let Some(id) = lane(key, i).checked_sub(1) {
                    let k = ranks[id as usize];
                    rank |= u64::from(if desc { !k } else { k });
                }
            }
            entries.push(Entry { rank, key, group });
        }
    }
    checked_sort(&mut entries, poll);
    Some(entries)
}

pub(super) struct Output<'a> {
    pub projection: &'a [usize],
    pub keys: &'a [(usize, bool)],
    pub ranks: &'a [u16],
    pub ids: &'a [TermId],
    pub rows: usize,
}

impl Output<'_> {
    pub(super) fn stream(
        &self,
        left: &Groups,
        right: &Groups,
        joins: Matches,
        poll: &impl Fn(),
    ) -> Option<(Vec<TermId>, usize, usize)> {
        let layout = Layout::read(left, right, self.keys.len(), poll)?;
        let (outer, inner) = if layout.transpose {
            (right, left)
        } else {
            (left, right)
        };
        if inner.packed.len() > 128 {
            return None;
        }
        let b = sorted(inner, self.keys, self.ranks, poll)?;
        // Ties may repeat physical rows. Distinct identifiers with the
        // same comparison rank need the original stable sort.
        if b.windows(2)
            .any(|w| w[0].rank == w[1].rank && w[0].key != w[1].key)
        {
            return None;
        }
        let enabled = joins.masks(outer.ranges.len(), layout.transpose, &b, poll)?;
        let a = sorted(outer, &self.keys[..layout.cut], self.ranks, poll)?;
        let capacity = self.rows.checked_mul(self.projection.len())?;
        let mut ids = Vec::new();
        ids.try_reserve_exact(capacity).ok()?;
        let mut emitted = 0usize;
        let mut runs = 0;
        let mut remaining = a.as_slice();
        while let Some(leader) = remaining.first() {
            let copies = run_length(remaining, &enabled, poll)?;
            let select = enabled[leader.group];
            for i in Bits(select) {
                let key = leader.key | b[i].key;
                let mut values = [TermId(0); WIDTH];
                for (dst, &k) in values.iter_mut().zip(self.projection) {
                    *dst = *self.ids.get(lane(key, k).checked_sub(1)? as usize)?;
                }
                if emitted.checked_add(copies)? > self.rows {
                    return None;
                }
                for _ in 0..copies {
                    if emitted.is_multiple_of(1024) {
                        poll()
                    }
                    ids.extend_from_slice(&values[..self.projection.len()]);
                    emitted += 1;
                }
                runs += 1;
            }
            remaining = &remaining[copies..];
        }
        (emitted == self.rows).then_some((ids, b.len(), runs))
    }
}

#[test]
fn equal_prefix_polls_and_checks_the_last_mask() {
    let mut rows: Vec<_> = (0..8193)
        .map(|_| Entry {
            rank: 0,
            key: 1,
            group: 0,
        })
        .collect();
    let polls = std::cell::Cell::new(0);
    let poll = || polls.set(polls.get() + 1);
    assert_eq!(run_length(&rows, &[1, 2], &poll), Some(rows.len()));
    assert!(polls.get() >= 4);
    rows.last_mut().unwrap().group = 1;
    assert_eq!(run_length(&rows, &[1, 2], &poll), None);
}
