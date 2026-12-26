//! Group one operand of a strict comparison. Preserve bag weights in the
//! separator sweep, before deduplicating incidences for the set aggregates.
//! All arrays are charged before allocation. The sorted arm buffers belong
//! to the caller and are compacted in place. No output pairs are produced.
use std::cmp::Ordering;

type Edge<K> = (K, u32);
type Span = [u32; 2];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(super) enum Mode {
    Direct,
    Sparse,
    Dense,
    Replay,
    Mirror,
    Keys,
    Bag,
}

impl Mode {
    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Direct => "ordered-count-direct",
            Self::Sparse => "ordered-count-sparse",
            Self::Dense => "ordered-count-dense",
            Self::Replay => "ordered-count-replay",
            Self::Mirror => "ordered-count-mirror",
            Self::Keys => "ordered-count-keys",
            Self::Bag => "ordered-count-bag",
        }
    }

    fn partners(self) -> bool {
        !matches!(self, Self::Keys | Self::Bag)
    }
}

#[derive(Default)]
struct Stats {
    keys: u64,
    rows: usize,
    left: usize,
    right: usize,
    opposite_groups: u64,
    multi: u64,
    opposite_multi: u64,
    descriptors: u64,
    postings: u64,
    dense: u64,
    classes: u64,
    probes: u64,
    visits: u64,
    first: u64,
    searches: u64,
    debt: u64,
    local: u64,
    total: u64,
    distinct: u64,
    payload: u64,
    observes_partners: bool,
    mirror: Option<Shared>,
}

struct Shared {
    unique: usize,
    kept: usize,
    price: u64,
}

struct Poll<'a> {
    check: &'a dyn Fn(),
    calls: usize,
}

impl Poll<'_> {
    fn tick(&mut self) {
        if self.calls.is_multiple_of(4096) {
            (self.check)()
        }
        self.calls = self.calls.wrapping_add(1);
    }

    fn compare<K: Ord>(&mut self, entries: &[Edge<K>], a: Span, b: Span) -> Ordering {
        let first = &entries[a[0] as usize..a[1] as usize];
        let second = &entries[b[0] as usize..b[1] as usize];
        for (s, t) in first.iter().zip(second) {
            self.tick();
            let order = s.0.cmp(&t.0);
            if !order.is_eq() {
                return order;
            }
        }
        first.len().cmp(&second.len())
    }
}

/// Returned arrays contain one entry per input rank. Unmatched groups have
/// zero bag multiplicity and are never emitted. The owner retains the charge.
pub(super) struct Counts<H> {
    bag: Vec<u64>,
    keys: Vec<u32>,
    partners: Vec<u32>,
    stats: Stats,
    _hold: H,
}

impl<H> Counts<H> {
    pub(super) fn compute<K: Copy + Ord>(
        left: &mut [Edge<K>],
        right: &mut [Edge<K>],
        names: usize,
        mode: Mode,
        check: &dyn Fn(),
        reserve: impl Fn(u64) -> H,
    ) -> Option<Self> {
        // Per-name partial sums and every prefix correction fit in |R|.
        // Bound even the sum of all bags before entering the hot loop.
        let l = u32::try_from(left.len()).ok()?;
        let r = match mode {
            Mode::Mirror if right.is_empty() => l,
            Mode::Mirror => return None,
            _ => u32::try_from(right.len()).ok()?,
        };
        i64::try_from(u64::from(l) * u64::from(r)).ok()?;
        let n = u32::try_from(names).ok()?;
        let mut poll = Poll { check, calls: 0 };
        for side in [&mut *left, &mut *right] {
            for &(_, x) in side.iter() {
                poll.tick();
                if x >= n {
                    return None;
                }
            }
            side.sort_unstable_by(|a, b| {
                poll.tick();
                a.cmp(b)
            });
        }
        let keys = if mode == Mode::Bag { 0 } else { names };
        let partners = if mode.partners() { names } else { 0 };
        let planes = names
            .checked_mul(size_of::<u64>())?
            .checked_add(keys.checked_mul(size_of::<u32>())?)?
            .checked_add(partners.checked_mul(size_of::<u32>())?)?;
        let live = u64::try_from(isize::try_from(planes).ok()?).ok()?;
        check();
        let hold = reserve(live);
        let bytes = (partners as u64) * 4;
        let _marks = reserve(bytes);
        let mut stamps = vec![0u32; partners];
        let mut result = Self {
            bag: vec![0; names],
            keys: vec![0; keys],
            partners: vec![0; partners],
            stats: Stats {
                payload: live + bytes,
                observes_partners: mode.partners(),
                ..Stats::default()
            },
            _hold: hold,
        };
        let _extra;
        let mut posting;
        let (left, right) = if mode == Mode::Mirror {
            let (start, n) = result.shared_runs(left, &mut stamps, &mut poll);
            // n <= the length of the original allocated Edge slice.
            let price = n.checked_mul(size_of::<Edge<K>>())? as u64;
            check();
            _extra = reserve(price);
            posting = Vec::with_capacity(n);
            let unique = &mut left[start..];
            let kept = result.shared_lists(unique, &stamps, &mut posting, &mut poll);
            debug_assert_eq!(n, posting.len());
            result.stats.payload += price;
            result.stats.mirror = Some(Shared {
                unique: unique.len(),
                kept,
                price,
            });
            (&mut unique[..kept], posting.as_mut_slice())
        } else {
            result.sweep(left, right, &mut stamps, &mut poll);
            if !mode.partners() {
                return Some(result);
            }
            let a = left.len() - result.stats.left;
            let b = right.len() - result.stats.right;
            (&mut left[a..], &mut right[b..])
        };
        left.sort_unstable_by(|a, b| {
            poll.tick();
            a.1.cmp(&b.1).then_with(|| a.0.cmp(&b.0))
        });
        // Never prune individual left signatures after this point. Removing
        // rare right keys per rank could split a class and duplicate work.
        let direct = mode == Mode::Direct;
        let mut rows = 0;
        for (x, &degree) in result.keys.iter().enumerate() {
            poll.tick();
            result.stats.opposite_groups += u64::from(stamps[x] > 0);
            result.stats.opposite_multi += u64::from(stamps[x] > 1);
            result.stats.multi += u64::from(degree > 1);
            rows += usize::from(degree > 1 || direct && degree == 1);
        }
        let temp = rows.checked_mul(size_of::<Span>() + size_of::<u32>())?;
        let temp = u64::try_from(isize::try_from(temp).ok()?).ok()?;
        let _work = reserve(temp);
        result.stats.payload += temp;
        let mut ranges = Vec::with_capacity(rows);
        result.select(mode, &stamps, &mut ranges, &mut poll);
        let mut changes = vec![0u32; rows];
        // The shared arm built exactly this filtered list on its packing pass.
        let right = if mode == Mode::Mirror {
            &right[..]
        } else {
            let mut w = 0;
            for i in 0..right.len() {
                poll.tick();
                if direct || stamps[right[i].1 as usize] > 1 {
                    right[w] = right[i];
                    w += 1;
                }
            }
            &right[..w]
        };
        result.stats.postings = right.len() as u64;
        result.stats.descriptors = ranges.len() as u64;
        let rank = |s: Span| left[s[0] as usize].1;
        ranges.sort_unstable_by(|&a, &b| {
            poll.compare(left, a, b).then_with(|| rank(a).cmp(&rank(b)))
        });
        for block in stamps.chunks_mut(4096) {
            check();
            block.fill(0);
        }
        let mut cursor = Cursor {
            left,
            right,
            changes: &mut changes,
            stamps: &mut stamps,
            poll,
            direct,
            base: 1,
        };
        let mut start = 0;
        while start < ranges.len() {
            let mut end = start + 1;
            while end < ranges.len()
                && cursor
                    .poll
                    .compare(left, ranges[start], ranges[end])
                    .is_eq()
            {
                end += 1
            }
            cursor.visit(&ranges[start..end], &mut result.stats, &mut result.partners);
            start = end;
        }
        for &v in &result.partners {
            cursor.poll.tick();
            result.stats.distinct += u64::from(v);
        }
        check();
        Some(result)
    }

    /// With one common arm, a run of weight c contributes c times the
    /// number of higher occurrences at its key. A right rank is active
    /// exactly when it has a strictly lower peer. Count the exact number
    /// of right records that survive the degree filter before allocating.
    fn shared_runs<K: Copy + Ord>(
        &mut self,
        data: &mut [Edge<K>],
        degree: &mut [u32],
        poll: &mut Poll<'_>,
    ) -> (usize, usize) {
        let (mut at, mut write) = (data.len(), data.len());
        let mut needed = 0;
        while at > 0 {
            let end = at;
            let key = data[at - 1].0;
            let mut greater = 0u32;
            while at > 0 && data[at - 1].0 == key {
                let last = at;
                let entry = data[at - 1];
                while at > 0 && data[at - 1] == entry {
                    poll.tick();
                    at -= 1;
                }
                let x = entry.1 as usize;
                if greater != 0 {
                    let mass = (last - at) as u64 * (end - last) as u64;
                    self.stats.rows += usize::from(self.bag[x] == 0);
                    self.stats.total += mass;
                    self.bag[x] += mass;
                    self.keys[x] += 1;
                    self.partners[x] += greater;
                    self.stats.local += u64::from(greater);
                    self.stats.left += 1;
                }
                let smaller = at > 0 && data[at - 1].0 == key;
                if smaller {
                    degree[x] += 1;
                    needed += match degree[x] {
                        1 => 0,
                        2 => 2,
                        _ => 1,
                    };
                    self.stats.right += 1;
                }
                if smaller || greater != 0 {
                    write -= 1;
                    data[write] = entry;
                }
                greater += 1;
            }
            self.stats.keys += u64::from(greater > 1);
        }
        (write, needed)
    }

    /// Retain all active keys of each multi-key group. Never redefine a
    /// signature using the partner's degree. The previously measured tail
    /// contains one copy of every rank at a nontrivial key, in key order.
    fn shared_lists<K: Copy + Ord>(
        &self,
        data: &mut [Edge<K>],
        degree: &[u32],
        right: &mut Vec<Edge<K>>,
        poll: &mut Poll<'_>,
    ) -> usize {
        let mut previous = None;
        let mut write = 0;
        for i in 0..data.len() {
            poll.tick();
            let e = data[i];
            let x = e.1 as usize;
            if previous == Some(e.0) && degree[x] > 1 {
                right.push(e);
            }
            if i + 1 < data.len() && data[i + 1].0 == e.0 && self.keys[x] > 1 {
                data[write] = e;
                write += 1;
            }
            previous = Some(e.0);
        }
        write
    }

    /// Right-to-left merge. For each (j,x) run use only distinct y strictly
    /// above x and the sum of their multiplicities. All writes are behind
    /// the scan, including unequal runs and unmatched separators.
    fn sweep<K: Copy + Ord>(
        &mut self,
        left: &mut [Edge<K>],
        right: &mut [Edge<K>],
        degrees: &mut [u32],
        poll: &mut Poll<'_>,
    ) {
        let (mut i, mut k) = (left.len(), right.len());
        let (mut wl, mut wr) = (i, k);
        while i > 0 && k > 0 {
            poll.tick();
            let j = left[i - 1].0;
            match j.cmp(&right[k - 1].0) {
                Ordering::Less => {
                    k -= 1;
                    continue;
                }
                Ordering::Greater => {
                    i -= 1;
                    continue;
                }
                Ordering::Equal => {}
            }
            let mut suffix = 0u64;
            let mut distinct = 0u32;
            while i > 0 && left[i - 1].0 == j {
                let end = i;
                let a = left[i - 1];
                while i > 0 && left[i - 1] == a {
                    poll.tick();
                    i -= 1;
                }
                while k > 0 && right[k - 1].0 == j && right[k - 1].1 > a.1 {
                    let b = right[k - 1];
                    while k > 0 && right[k - 1] == b {
                        poll.tick();
                        k -= 1;
                        suffix += 1;
                    }
                    distinct += 1;
                    if !degrees.is_empty() {
                        degrees[b.1 as usize] += 1;
                        wr -= 1;
                        right[wr] = b;
                    }
                }
                if distinct == 0 {
                    continue;
                }
                let x = a.1 as usize;
                self.stats.rows += usize::from(self.bag[x] == 0);
                let product = (end - i) as u64 * suffix;
                self.stats.total += product;
                self.bag[x] += product;
                if !self.keys.is_empty() {
                    self.keys[x] += 1;
                }
                if !self.partners.is_empty() {
                    self.partners[x] += distinct;
                    self.stats.local += u64::from(distinct);
                    wl -= 1;
                    left[wl] = a;
                }
            }
            self.stats.keys += u64::from(distinct > 0);
            while k > 0 && right[k - 1].0 == j {
                poll.tick();
                k -= 1;
            }
        }
        self.stats.left = left.len() - wl;
        self.stats.right = right.len() - wr;
    }

    /// Each member of the right suffix contributes exactly once if even
    /// the minimum opposite degree forces a nonempty key intersection.
    fn select(&mut self, mode: Mode, degrees: &[u32], ranges: &mut Vec<Span>, poll: &mut Poll<'_>) {
        let mut end = self
            .stats
            .mirror
            .as_ref()
            .map_or(self.stats.left, |m| m.kept) as u32;
        let mut suffix = 0u32;
        let mut minimum = u32::MAX;
        for x in (0..self.keys.len()).rev() {
            poll.tick();
            let d = self.keys[x];
            let start = if mode == Mode::Mirror && d == 1 {
                end
            } else {
                end - d
            };
            if d != 0 {
                if mode == Mode::Dense
                    && suffix > 0
                    && u64::from(d) + u64::from(minimum) > self.stats.keys
                {
                    self.partners[x] = suffix;
                    self.stats.dense += 1;
                } else if d > 1 || mode == Mode::Direct {
                    ranges.push([start, end]);
                }
            }
            end = start;
            if degrees[x] > 0 {
                suffix += 1;
                minimum = minimum.min(degrees[x]);
            }
        }
        debug_assert_eq!(end, 0);
    }

    pub(super) fn len(&self) -> usize {
        self.stats.rows
    }

    pub(super) fn emit(&self, check: &dyn Fn(), mut push: impl FnMut(usize, u64, u32, u32)) {
        for (x, &weight) in self.bag.iter().enumerate() {
            if x.is_multiple_of(4096) {
                check()
            }
            if weight > 0 {
                push(
                    x,
                    weight,
                    self.partners.get(x).copied().unwrap_or(0),
                    self.keys.get(x).copied().unwrap_or(0),
                );
            }
        }
    }

    pub(super) fn report(&self, mut note: impl FnMut(&'static str, u64)) {
        let s = &self.stats;
        note("active_keys", s.keys);
        note("bag_total", s.total);
        note("kernel_bytes", s.payload);
        if let Some(m) = &s.mirror {
            note("nontrivial_incidences", m.unique as u64);
            note("signature_incidences", m.kept as u64);
            note("posting_bytes", m.price);
        }
        if !s.observes_partners {
            return;
        }
        note("active_left", s.left as u64);
        note("active_right", s.right as u64);
        note("opposite_groups", s.opposite_groups);
        note("multi_left", s.multi);
        note("multi_right", s.opposite_multi);
        note("dense_groups", s.dense);
        note("descriptors", s.descriptors);
        note("postings", s.postings);
        note("profiles", s.classes);
        note("suffix_probes", s.probes);
        note("suffix_updates", s.visits);
        note("profile_cells", s.first);
        note("searches", s.searches);
        note("correction", s.debt);
        note("local_pairs", s.local);
        note("distinct_pairs", s.distinct);
    }
}

struct Cursor<'a, K> {
    left: &'a [Edge<K>],
    right: &'a [Edge<K>],
    changes: &'a mut [u32],
    stamps: &'a mut [u32],
    poll: Poll<'a>,
    direct: bool,
    base: u64,
}

impl<K: Copy + Ord> Cursor<'_, K> {
    /// Direct adds one prefix on each first hit. Sparse starts with one
    /// contribution per separator and removes a prefix on each repeat.
    fn visit(&mut self, class: &[Span], s: &mut Stats, counts: &mut [u32]) {
        let first = class[0];
        let members = &self.left[first[0] as usize..first[1] as usize];
        let low = members[0].1;
        let tag = self.base as u32;
        s.classes += 1;
        for &(j, _) in members {
            self.poll.tick();
            s.probes += 1;
            let cut = self.right.partition_point(|&v| v <= (j, low));
            for &(key, y) in &self.right[cut..] {
                if key != j {
                    break;
                }
                self.poll.tick();
                s.visits += 1;
                let seen = &mut self.stamps[y as usize];
                if *seen < tag {
                    *seen = tag;
                    s.first += 1;
                    if !self.direct {
                        continue;
                    }
                } else if self.direct {
                    continue;
                }
                let prefix = if *seen == tag {
                    s.searches += 1;
                    let n = class.partition_point(|a| self.left[a[0] as usize].1 < y) as u32;
                    if !self.direct {
                        *seen = tag + n
                    }
                    n
                } else {
                    *seen - tag
                };
                self.changes[prefix as usize - 1] += 1;
                if !self.direct {
                    s.debt += u64::from(prefix)
                }
            }
        }
        let mut running = 0u32;
        for (i, row) in class.iter().enumerate().rev() {
            self.poll.tick();
            running += std::mem::take(&mut self.changes[i]);
            let x = self.left[row[0] as usize].1 as usize;
            counts[x] = if self.direct {
                running
            } else {
                counts[x] - running
            };
            debug_assert!(counts[x] > 0);
        }
        // A sparse class of size m needs m+1 tags for the first hit
        // and its possible endpoints. All intervals together use <=2M
        // tags for M multi-key left names, bounded by |L|. Direct mode
        // needs one tag per class. Only the final next tag may exceed u32.
        self.base += if self.direct {
            1
        } else {
            1 + class.len() as u64
        };
    }
}

#[cfg(test)]
mod mirror_tests {
    use super::{Counts, Edge, Mode};
    use std::cell::Cell;
    use std::collections::{BTreeMap, BTreeSet};

    type Row = (usize, u64, u32, u32);
    type Metrics = BTreeMap<&'static str, u64>;

    fn run(input: &[Edge<u64>], mode: Mode) -> (Vec<Row>, Metrics) {
        let mut left = input.to_vec();
        let mut right = if mode == Mode::Mirror {
            Vec::new()
        } else {
            input.iter().copied().rev().collect()
        };
        let charges = Cell::new(0);
        let result = Counts::compute(&mut left, &mut right, 3, mode, &|| {}, |n| {
            charges.set(charges.get() + n);
        })
        .unwrap();
        let mut rows = Vec::new();
        let mut counts = BTreeMap::new();
        result.emit(&|| {}, |x, b, d, k| rows.push((x, b, d, k)));
        result.report(|k, v| assert!(counts.insert(k, v).is_none()));
        assert_eq!(counts["kernel_bytes"], charges.get());
        if mode == Mode::Mirror {
            assert_eq!(
                counts["posting_bytes"],
                counts["postings"] * size_of::<Edge<u64>>() as u64
            );
            assert_eq!(
                counts["kernel_bytes"],
                60 + 12 * counts["multi_left"] + counts["posting_bytes"]
            );
        }
        (rows, counts)
    }

    fn product(input: &[Edge<u64>]) -> Vec<Row> {
        let mut rows = Vec::new();
        for x in 0..3 {
            let mut partners = BTreeSet::new();
            let mut keys = BTreeSet::new();
            let mut bag = 0;
            for &(j, a) in input {
                for &(k, b) in input {
                    if j == k && a == x && a < b {
                        bag += 1;
                        partners.insert(b);
                        keys.insert(j);
                    }
                }
            }
            if bag > 0 {
                rows.push((x as usize, bag, partners.len() as u32, keys.len() as u32));
            }
        }
        rows
    }

    #[test]
    fn two_keys_three_values_zero_one_or_two_witnesses() {
        for mask in 0..729 {
            let mut input = Vec::new();
            let mut digits = mask;
            for i in 0..6 {
                for _ in 0..digits % 3 {
                    input.push((u64::MAX - i / 3, (i % 3) as u32));
                }
                digits /= 3;
            }
            let expected = product(&input);
            let (separate, mut baseline) = run(&input, Mode::Sparse);
            let (replay, replay_notes) = run(&input, Mode::Replay);
            let (mirror, mut notes) = run(&input, Mode::Mirror);
            assert_eq!(expected, separate);
            assert_eq!(expected, replay);
            assert_eq!(expected, mirror);
            assert_eq!(baseline, replay_notes);
            baseline.remove("kernel_bytes");
            for key in [
                "nontrivial_incidences",
                "signature_incidences",
                "posting_bytes",
                "kernel_bytes",
            ] {
                assert!(notes.remove(key).is_some());
            }
            assert_eq!(baseline, notes);
        }
        assert!(
            Counts::compute(
                &mut [(1u64, 0)],
                &mut [(1u64, 1)],
                3,
                Mode::Mirror,
                &|| {},
                |_| (),
            )
            .is_none()
        );
    }
}
