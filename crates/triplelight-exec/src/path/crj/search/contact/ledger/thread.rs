//! The first tentative ordinal shares its word with the suffix cursor.
//! On suspension these become the reverse group and next job. A later
//! obligation stays in the matching ledger entry until service. Only
//! the ledger codec knows how these fields coexist with live credits.
//! Every link uses ordinal+1. A numeric cursor has no sentinel.
use super::super::{Plan, Shore, Space};
use super::{Credit, packing::Packing};

pub(super) type Waiting = [Option<u32>; 2];
pub(in super::super) type Position = (usize, usize);
use std::fmt::Write;

pub(super) struct Due {
    packing: Packing,
    head: u32,
    drains: u64,
    passes: u64,
    moved: u64,
    corrected: u64,
    encoded: u64,
    decoded: u64,
    divisions: u64,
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
        self.packing.relink(&mut self.words[j], next);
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

impl Due {
    pub(super) fn choose(opened: usize, columns: usize, plan: Plan) -> Option<Self> {
        let packing = if plan == Plan::Twin {
            Packing::paired(opened, columns)?
        } else {
            Packing::select(opened, columns, plan == Plan::Wide)?
        };
        Some(Self {
            packing,
            head: 0,
            drains: 0,
            passes: 0,
            moved: 0,
            corrected: 0,
            encoded: 0,
            decoded: 0,
            divisions: 0,
        })
    }

    pub(super) fn two(&self) -> bool {
        self.packing.two()
    }

    pub(super) fn corrected(&self) -> u64 {
        self.corrected
    }

    pub(super) fn deposit(&mut self, at: &mut Credit, weight: u64) -> Option<()> {
        self.packing.deposit(at, weight)?;
        self.encoded += u64::from(self.two());
        Some(())
    }

    pub(super) fn read(&self, word: &mut u32, at: &Credit) -> Waiting {
        let (cursor, tentative) = self.packing.read(*word, at);
        let other = self.packing.following(at);
        *word = cursor;
        [tentative.checked_sub(1), other]
    }

    pub(super) fn save(&self, word: &mut u32, at: &mut Credit, [first, second]: Waiting) {
        let cursor = *word;
        self.packing
            .store(word, at, cursor, first.map_or(0, |k| k + 1), second);
    }

    pub(super) fn post(
        &self,
        word: &mut u32,
        (g, j): Position,
        ledger: &mut [Credit],
        row: usize,
        second: Option<u32>,
    ) {
        // A single physical ledger entry can supply both fields.
        let next = self.packing.replace(&mut ledger[row], j as u32 + 1);
        self.packing
            .store(word, &mut ledger[j], next, g as u32, second);
    }

    pub(super) fn following(&self, at: &Credit) -> Option<u32> {
        self.packing.following(at)
    }

    /// The old link is consumed before a second job is posted. For
    /// a settled negative the unused all-ones group means withdraw
    /// the provisional credit at entry without visiting the cell.
    pub(super) fn repost(
        &self,
        word: &mut u32,
        j: usize,
        ledger: &mut [Credit],
        row: usize,
        correction: bool,
    ) {
        let group = if correction {
            self.packing.correction()
        } else {
            self.packing.read(*word, &ledger[j]).1 as usize
        };
        self.post(word, (group, j), ledger, row, None);
    }

    pub(super) fn start(
        &mut self,
        i: usize,
        ledger: &mut [Credit],
        columns: Shore<'_>,
        words: &mut [u32],
        global: &Credit,
        space: &Space<'_>,
    ) -> Option<Credit> {
        if self.head != 0 {
            return None;
        }
        let (mut row, first) = self.packing.enter(&mut ledger[i]);
        self.decoded += u64::from(self.two() && row.pairs() != 0);
        self.divisions += u64::from(self.two() && row.mass() > row.pairs());
        // Merge after decoding to avoid any division when all
        // contributions belong to the common closed suffix.
        row.merge(global)?;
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
        let mut work = 0usize;
        while current != 0 {
            if work.is_multiple_of(4096) {
                space.check();
            }
            work += 1;
            let (key, next) = links.job(current);
            withdraw(index(current))?;
            if self.two() && (key >> self.packing.width()) as usize == self.packing.correction() {
                self.corrected += 1;
                current = next;
                continue;
            }
            if let Some(prior) = previous {
                difference |= prior ^ key;
                ordered &= prior > key;
            }
            previous = Some(key);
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

    pub(super) fn record(roster: Option<&Self>, out: &mut String, plan: Plan) {
        let (bits, d, p, m) = roster.map_or((0, 0, 0, 0), |r| {
            (r.packing.width(), r.drains, r.passes, r.moved)
        });
        if matches!(plan, Plan::Wide | Plan::Twin) {
            write!(out, r#","thread_bits":{bits}"#).unwrap();
        }
        if plan == Plan::Twin {
            let (encoded, decoded, divisions) =
                roster.map_or((0, 0, 0), |r| (r.encoded, r.decoded, r.divisions));
            write!(out,r#","twin_active":{},"twin_encoded":{encoded},"twin_decoded":{decoded},"twin_divisions":{divisions}"#,roster.is_some_and(Self::two)).unwrap();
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
        let roster = Due::choose(n, n, Plan::Thread).unwrap();
        assert!(Due::choose(n + 1, 1, Plan::Thread).is_none());
        let mut row = Credit::default();
        let mut word = n as u32;
        roster.save(&mut word, &mut row, [Some((n - 1) as u32), None]);
        assert_eq!(word, u32::MAX);
        assert_eq!(roster.read(&mut word, &row), [Some((n - 1) as u32), None]);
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
        let mut roster = Due::choose(n, n, Plan::Wide).unwrap();
        assert_eq!(roster.packing.width(), width);
        for k in 0..n {
            let j = (k * 256) % n;
            let g = (j * 257 + 1024) % n;
            let i = k % expected.len();
            roster.post(&mut words[j], (g, j), &mut rows, i, None);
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
    fn sorting_and_reposting_keep_the_companion_on_its_own_column() {
        let space = Space::new(None, 0, None).unwrap();
        for w in 10..=16 {
            let n = (1usize << w) - 1;
            let mut rows = vec![Credit::default(); n];
            let mut words = vec![0; n];
            let mut roster = Due::choose(n, n, Plan::Twin).unwrap();
            let mut due = vec![Vec::new(); 8];
            for k in 0..n {
                let j = k * 256 % n;
                let g = (j * 257 + 7) % n;
                let row = k % 7;
                let extra = Some(((n - 1) - k) as u32);
                roster.post(&mut words[j], (g, j), &mut rows, row, extra);
                due[row].push((g, j, extra));
            }
            for i in 0..8 {
                let (_, first) = roster.packing.enter(&mut rows[i]);
                let mut links = Links {
                    packing: roster.packing,
                    words: &mut words,
                    ledger: &mut rows,
                };
                roster
                    .arrange(first, &mut links, &space, |_| Some(()))
                    .unwrap();
                let mut jobs = std::mem::take(&mut due[i]);
                jobs.sort_unstable();
                for (g, j, extra) in jobs {
                    assert_eq!(roster.before(Some((g, j)), &words, &rows), None);
                    assert_eq!(roster.before(None, &words, &rows), Some(j));
                    assert_eq!(roster.following(&rows[j]), extra);
                    if i < 7 {
                        let negative = j.is_multiple_of(3);
                        roster.repost(&mut words[j], j, &mut rows, 7, negative);
                        if !negative {
                            due[7].push((g, j, None));
                        }
                    }
                }
                assert!(roster.empty());
            }
            assert_eq!(roster.corrected(), n.div_ceil(3) as u64);
        }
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
                let Some(mut roster) = Due::choose(n, n, Plan::Wide) else {
                    assert!(n > top);
                    continue;
                };
                let pack = roster.packing;
                let last = n - 1;
                for j in [0, 1, last] {
                    rows[j] = Credit::default();
                    words[j] = n as u32;
                    roster.save(&mut words[j], &mut rows[j], [Some(last as u32), None]);
                    assert_eq!(
                        roster.read(&mut words[j], &rows[j]),
                        [Some(last as u32), None]
                    );
                    assert_eq!(words[j], n as u32);
                    roster.save(&mut words[j], &mut rows[j], [None, None]);
                    assert_eq!(roster.read(&mut words[j], &rows[j]), [None, None]);
                }
                // The largest column and its due row share the same
                // ledger entry. Its link later occurs as a successor.
                roster.post(&mut words[last], (last, last), &mut rows, last, None);
                roster.post(&mut words[1], (1, 1), &mut rows, 1, None);
                roster.post(&mut words[0], (0, 0), &mut rows, last, None);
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
