//! One 32-bit word per column already exists for suffix progress.
//! Before suspension it holds a cursor and an optional tentative row.
//! After unlinking the cursor is dead, so reuse its word as the
//! original group ordinal and a link to the next job with that deadline.
//!
//! An index stored as a link uses ordinal+1. Zero terminates a list.
//! A numeric cursor may itself equal 65535 and never uses a sentinel.
use super::{Credit, Position, Shore, Space};
use std::fmt::Write;

#[derive(Default)]
pub(super) struct Roster {
    head: u16,
    drains: u64,
    passes: u64,
    moved: u64,
}

fn index(link: u16) -> usize {
    usize::from(link) - 1
}

fn pair(words: &[u32], link: u16) -> (u16, u16) {
    let slot = words[index(link)];
    ((slot >> 16) as u16, slot as u16)
}

fn connect(words: &mut [u32], link: u16, next: u16) {
    let slot = &mut words[index(link)];
    *slot = (*slot & 0xffff_0000) | u32::from(next);
}

/// Stable least-significant digit passes. Four pairs of 16-bit
/// head/tail ordinals fit in a constant 16 bytes of stack scratch.
#[derive(Default, Copy, Clone)]
struct Bucket {
    head: u16,
    tail: u16,
}

impl Bucket {
    fn append(&mut self, words: &mut [u32], head: u16, tail: u16) {
        if self.head == 0 {
            self.head = head;
        } else {
            connect(words, self.tail, head);
        }
        self.tail = tail;
    }
}

impl Roster {
    pub(super) fn accepts(m: usize, n: usize) -> bool {
        u16::try_from(m.max(n)).is_ok()
    }

    pub(super) fn read(word: &mut u32) -> Option<u32> {
        let tentative = (*word >> 16).checked_sub(1);
        *word &= 0xffff;
        tentative
    }

    pub(super) fn save(word: &mut u32, hole: u32) {
        debug_assert!(*word <= u32::from(u16::MAX) && hole < u32::from(u16::MAX));
        *word |= (hole + 1) << 16;
    }

    pub(super) fn post(word: &mut u32, (g, j): Position, row: &mut Credit) {
        let next = row.link_due((j + 1) as u16);
        *word = ((g as u32) << 16) | u32::from(next);
    }

    /// Jobs were prepended in creation order. Reverse that order
    /// during withdrawal. Often all jobs for a deadline arrived in
    /// one ordered row, leaving no sorting work. Only varying digit
    /// positions can require a pass for mixed creation times.
    pub(super) fn start(
        &mut self,
        row: &mut Credit,
        columns: Shore<'_>,
        words: &mut [u32],
        space: &Space<'_>,
    ) -> Option<()> {
        if self.head != 0 {
            return None;
        }
        let first = row.link_due(0);
        if first == 0 {
            return Some(());
        }
        self.drains += 1;
        self.arrange(first, words, space, |j| row.withdraw(columns.weight(j)))
    }

    fn arrange(
        &mut self,
        mut current: u16,
        words: &mut [u32],
        space: &Space<'_>,
        mut withdraw: impl FnMut(usize) -> Option<()>,
    ) -> Option<()> {
        let mut previous = None;
        let mut difference = 0u32;
        let mut ordered = true;
        let mut count = 0usize;
        while current != 0 {
            if count.is_multiple_of(4096) {
                space.check();
            }
            let (group, next) = pair(words, current);
            let key = (u32::from(group) << 16) | u32::from(current);
            if let Some(prior) = previous {
                difference |= prior ^ key;
                ordered &= prior > key;
            }
            previous = Some(key);
            withdraw(index(current))?;
            connect(words, current, self.head);
            self.head = current;
            current = next;
            count += 1;
        }
        if ordered {
            return Some(());
        }
        for shift in (0..32).step_by(2) {
            if difference & (3u32 << shift) != 0 {
                self.passes += 1;
                self.moved += count as u64;
                self.head = pass(self.head, words, shift, space);
            }
        }
        Some(())
    }

    pub(super) fn before(&mut self, stop: Option<Position>, words: &[u32]) -> Option<usize> {
        if self.head == 0 {
            return None;
        }
        let (group, next) = pair(words, self.head);
        let j = index(self.head);
        if stop.is_some_and(|limit| (usize::from(group), j) >= limit) {
            return None;
        }
        self.head = next;
        Some(j)
    }

    pub(super) fn empty(&self) -> bool {
        self.head == 0
    }

    pub(super) fn record(&self, out: &mut String) {
        write!(
            out,
            r#","thread_drains":{},"thread_passes":{},"thread_moved":{}"#,
            self.drains, self.passes, self.moved
        )
        .unwrap();
    }
}

fn pass(mut item: u16, words: &mut [u32], shift: u32, space: &Space<'_>) -> u16 {
    let mut parts = [Bucket::default(); 4];
    let mut work = 0usize;
    while item != 0 {
        if work.is_multiple_of(4096) {
            space.check();
        }
        let (group, next) = pair(words, item);
        let key = (u32::from(group) << 16) | u32::from(item);
        parts[((key >> shift) & 3) as usize].append(words, item, item);
        item = next;
        work += 1;
    }
    let mut all = Bucket::default();
    for part in parts {
        if part.head != 0 {
            all.append(words, part.head, part.tail);
        }
    }
    connect(words, all.tail, 0);
    all.head
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn count_and_cursor_can_both_reach_their_maximum() {
        let n = usize::from(u16::MAX);
        assert!(Roster::accepts(n, n));
        assert!(!Roster::accepts(n + 1, 1));
        let mut row = Credit::default();
        let mut word = n as u32;
        Roster::save(&mut word, (n - 1) as u32);
        assert_eq!(word, u32::MAX);
        assert_eq!(Roster::read(&mut word), Some((n - 1) as u32));
        assert_eq!(word, n as u32);
        Roster::post(&mut word, (n - 1, n - 1), &mut row);
        for _ in 0..n {
            row.add(2).unwrap();
        }
        assert_eq!(row.link_due(0), u16::MAX);
        assert_eq!(row.pairs(), n as u64);
        row.withdraw(2).unwrap();
        assert_eq!(row.mass(), 2 * (n as u64 - 1));
    }

    #[test]
    fn disjoint_deadlines_and_new_insertions_keep_every_digit() {
        let n = usize::from(u16::MAX);
        let space = Space::new(None, 0, None).unwrap();
        let mut words = vec![0; n];
        let mut rows = vec![Credit::default(); 7];
        let mut expected = vec![Vec::new(); 7];
        let mut roster = Roster::default();
        for k in 0..n {
            let j = (k * 256) % n;
            let g = (j * 257 + 1024) % n;
            let i = k % rows.len();
            Roster::post(&mut words[j], (g, j), &mut rows[i]);
            expected[i].push((g, j));
        }
        for (i, row) in rows.iter_mut().enumerate() {
            let mut due = expected[i].clone();
            due.sort_unstable();
            let mut entries = 0;
            roster
                .arrange(row.link_due(0), &mut words, &space, |_| {
                    entries += 1;
                    Some(())
                })
                .unwrap();
            assert_eq!(entries, due.len());
            for (g, j) in due {
                assert_eq!(roster.before(Some((g, j)), &words), None);
                assert_eq!(roster.before(Some((g, j + 1)), &words), Some(j));
            }
            assert!(roster.empty());
        }
        assert!(roster.passes > 0 && roster.passes <= 16 * 7);
        assert!(roster.moved <= 16 * n as u64);
    }
}
