//! Before suspension a column owns a cursor and optional tentative
//! row. Once unlinked, these become its reverse group and next job.
//! The ledger codec hides any high bits shared with the matching row.
//! Every link uses ordinal+1. A numeric cursor has no sentinel.
use super::super::ledger::Packing;
use super::{Credit, Position, Shore, Space};
use std::fmt::Write;

pub(super) struct Roster {
    packing: Packing,
    head: u32,
    drains: u64,
    passes: u64,
    moved: u64,
}

fn index(link: u32) -> usize {
    link as usize - 1
}

struct Links<'a> {
    packing: Packing,
    words: &'a mut [u32],
    ledger: &'a mut [Credit],
}

impl Links<'_> {
    fn job(&self, link: u32) -> (u64, u32) {
        let j = index(link);
        let (next, group) = self.packing.read(self.words[j], &self.ledger[j]);
        let key = (u64::from(group) << self.packing.width()) | u64::from(link);
        (key, next)
    }

    fn connect(&mut self, link: u32, next: u32) {
        let j = index(link);
        let (_, group) = self.packing.read(self.words[j], &self.ledger[j]);
        self.packing
            .write(&mut self.words[j], &mut self.ledger[j], next, group);
    }
}

#[derive(Default, Copy, Clone)]
struct Bucket {
    head: u32,
    tail: u32,
}

impl Bucket {
    fn append(&mut self, links: &mut Links<'_>, head: u32, tail: u32) {
        if self.head == 0 {
            self.head = head;
        } else {
            links.connect(self.tail, head);
        }
        self.tail = tail;
    }
}

impl Roster {
    pub(super) fn choose(opened: usize, columns: usize, extend: bool) -> Option<Self> {
        Some(Self {
            packing: Packing::select(opened, columns, extend)?,
            head: 0,
            drains: 0,
            passes: 0,
            moved: 0,
        })
    }

    pub(super) fn read(&self, word: &mut u32, at: &Credit) -> Option<u32> {
        let (cursor, tentative) = self.packing.read(*word, at);
        *word = cursor;
        tentative.checked_sub(1)
    }

    pub(super) fn save(&self, word: &mut u32, at: &mut Credit, hole: Option<u32>) {
        let cursor = *word;
        self.packing
            .write(word, at, cursor, hole.map_or(0, |k| k + 1));
    }

    pub(super) fn post(&self, word: &mut u32, (g, j): Position, ledger: &mut [Credit], row: usize) {
        // A single physical ledger entry can supply both fields.
        let next = self.packing.replace(&mut ledger[row], j as u32 + 1);
        self.packing.write(word, &mut ledger[j], next, g as u32);
    }

    pub(super) fn start(
        &mut self,
        i: usize,
        ledger: &mut [Credit],
        columns: Shore<'_>,
        words: &mut [u32],
        space: &Space<'_>,
    ) -> Option<Credit> {
        if self.head != 0 {
            return None;
        }
        let (mut row, first) = self.packing.enter(&mut ledger[i]);
        if first != 0 {
            self.drains += 1;
            let mut links = Links {
                packing: self.packing,
                words,
                ledger,
            };
            self.arrange(first, &mut links, space, |j| {
                row.withdraw(columns.weight(j))
            })?;
        }
        Some(row)
    }

    /// Reverse prepends during withdrawal. A list created by one
    /// ordered scan needs no sorting work. Mixed creation times can
    /// require at most one stable pass per varying two-bit digit.
    fn arrange(
        &mut self,
        mut current: u32,
        links: &mut Links<'_>,
        space: &Space<'_>,
        mut withdraw: impl FnMut(usize) -> Option<()>,
    ) -> Option<()> {
        let mut previous = None;
        let mut difference = 0u64;
        let mut ordered = true;
        let mut count = 0usize;
        while current != 0 {
            if count.is_multiple_of(4096) {
                space.check();
            }
            let (key, next) = links.job(current);
            if let Some(prior) = previous {
                difference |= prior ^ key;
                ordered &= prior > key;
            }
            previous = Some(key);
            withdraw(index(current))?;
            links.connect(current, self.head);
            self.head = current;
            current = next;
            count += 1;
        }
        if ordered {
            return Some(());
        }
        for shift in (0..2 * self.packing.width()).step_by(2) {
            if difference & (3u64 << shift) != 0 {
                self.passes += 1;
                self.moved += count as u64;
                self.head = pass(self.head, links, shift, space);
            }
        }
        Some(())
    }

    pub(super) fn before(
        &mut self,
        stop: Option<Position>,
        words: &[u32],
        ledger: &[Credit],
    ) -> Option<usize> {
        if self.head == 0 {
            return None;
        }
        let j = index(self.head);
        let (next, group) = self.packing.read(words[j], &ledger[j]);
        if stop.is_some_and(|limit| (group as usize, j) >= limit) {
            return None;
        }
        self.head = next;
        Some(j)
    }

    pub(super) fn empty(&self) -> bool {
        self.head == 0
    }

    pub(super) fn record(roster: Option<&Self>, out: &mut String, wide: bool) {
        let (bits, d, p, m) = roster.map_or((0, 0, 0, 0), |r| {
            (r.packing.width(), r.drains, r.passes, r.moved)
        });
        if wide {
            write!(out, r#","thread_bits":{bits}"#).unwrap();
        }
        write!(
            out,
            r#","thread_active":{},"thread_drains":{d},"thread_passes":{p},"thread_moved":{m}"#,
            roster.is_some()
        )
        .unwrap();
    }
}

fn pass(mut item: u32, links: &mut Links<'_>, shift: u32, space: &Space<'_>) -> u32 {
    let mut parts = [Bucket::default(); 4];
    let mut work = 0usize;
    while item != 0 {
        if work.is_multiple_of(4096) {
            space.check();
        }
        let (key, next) = links.job(item);
        parts[((key >> shift) & 3) as usize].append(links, item, item);
        item = next;
        work += 1;
    }
    let mut all = Bucket::default();
    for part in parts {
        if part.head != 0 {
            all.append(links, part.head, part.tail);
        }
    }
    links.connect(all.tail, 0);
    all.head
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn count_and_cursor_can_both_reach_their_maximum() {
        let n = usize::from(u16::MAX);
        let roster = Roster::choose(n, n, false).unwrap();
        assert!(Roster::choose(n + 1, 1, false).is_none());
        let mut row = Credit::default();
        let mut word = n as u32;
        roster.save(&mut word, &mut row, Some((n - 1) as u32));
        assert_eq!(word, u32::MAX);
        assert_eq!(roster.read(&mut word, &row), Some((n - 1) as u32));
        assert_eq!(word, n as u32);
        roster.packing.replace(&mut row, n as u32);
        for _ in 0..n {
            row.add(2).unwrap();
        }
        assert_eq!(row.link_due(0), u16::MAX);
        assert_eq!(row.pairs(), n as u64);
        row.withdraw(2).unwrap();
        assert_eq!(row.mass(), 2 * (n as u64 - 1));
    }

    fn check_sort(n: usize, width: u32) {
        let space = Space::new(None, 0, None).unwrap();
        let mut words = vec![0; n];
        let mut rows = vec![Credit::default(); n];
        let mut expected = vec![Vec::new(); 7];
        let mut roster = Roster::choose(n, n, true).unwrap();
        assert_eq!(roster.packing.width(), width);
        for k in 0..n {
            let j = (k * 256) % n;
            let g = (j * 257 + 1024) % n;
            let i = k % expected.len();
            roster.post(&mut words[j], (g, j), &mut rows, i);
            expected[i].push((g, j));
        }
        for (i, mut due) in expected.into_iter().enumerate() {
            due.sort_unstable();
            let mut entries = 0usize;
            let (_, first) = roster.packing.enter(&mut rows[i]);
            let mut links = Links {
                packing: roster.packing,
                words: &mut words,
                ledger: &mut rows,
            };
            roster
                .arrange(first, &mut links, &space, |_| {
                    entries += 1;
                    Some(())
                })
                .unwrap();
            assert_eq!(entries, due.len());
            for (g, j) in due {
                assert_eq!(roster.before(Some((g, j)), &words, &rows), None);
                assert_eq!(roster.before(Some((g, j + 1)), &words, &rows), Some(j));
            }
            assert!(roster.empty());
        }
        assert!(roster.passes > 0 && roster.passes <= u64::from(width) * 7);
        assert!(roster.moved <= u64::from(width) * n as u64);
    }

    #[test]
    fn disjoint_deadlines_and_new_insertions_keep_every_digit() {
        check_sort(65535, 16);
        check_sort(131071, 17);
    }

    #[test]
    fn suspended_lists_survive_entry_at_every_width_boundary() {
        let space = Space::new(None, 0, None).unwrap();
        let top = (1usize << 21) - 1;
        let mut rows = vec![Credit::default(); top];
        let mut words = vec![0u32; top];
        for w in 16..=21 {
            let pivot = 1usize << w;
            for n in [pivot - 1, pivot, pivot + 1] {
                let Some(mut roster) = Roster::choose(n, n, true) else {
                    assert!(n > top);
                    continue;
                };
                let pack = roster.packing;
                let last = n - 1;
                for j in [0, 1, last] {
                    rows[j] = Credit::default();
                    words[j] = n as u32;
                    roster.save(&mut words[j], &mut rows[j], Some(last as u32));
                    assert_eq!(roster.read(&mut words[j], &rows[j]), Some(last as u32));
                    assert_eq!(words[j], n as u32);
                    roster.save(&mut words[j], &mut rows[j], None);
                    assert_eq!(roster.read(&mut words[j], &rows[j]), None);
                }
                // The largest column and its due row share the same
                // ledger entry. Its link later occurs as a successor.
                roster.post(&mut words[last], (last, last), &mut rows, last);
                roster.post(&mut words[1], (1, 1), &mut rows, 1);
                roster.post(&mut words[0], (0, 0), &mut rows, last);
                rows[last].add(4).unwrap();
                let mut global = Credit::default();
                global.add(1).unwrap();
                global.add(2).unwrap();
                rows[last].merge(&global).unwrap();
                let (mut prior, head) = pack.enter(&mut rows[last]);
                assert_eq!(head, 1);
                let mut links = Links {
                    packing: pack,
                    words: &mut words,
                    ledger: &mut rows,
                };
                roster
                    .arrange(head, &mut links, &space, |j| {
                        prior.withdraw(if j == 0 { 1 } else { 2 })
                    })
                    .unwrap();
                assert_eq!((prior.pairs(), prior.mass()), (1, 4));
                assert_eq!(roster.before(Some((0, 0)), &words, &rows), None);
                assert_eq!(roster.before(Some((last, last)), &words, &rows), Some(0));
                assert_eq!(roster.before(None, &words, &rows), Some(last));
                assert!(roster.empty());
                let (_, head) = pack.enter(&mut rows[1]);
                assert_eq!(head, 2);
                let mut links = Links {
                    packing: pack,
                    words: &mut words,
                    ledger: &mut rows,
                };
                roster
                    .arrange(head, &mut links, &space, |_| Some(()))
                    .unwrap();
                assert_eq!(roster.before(None, &words, &rows), Some(1));
                assert!(roster.empty());
            }
        }
    }
}
