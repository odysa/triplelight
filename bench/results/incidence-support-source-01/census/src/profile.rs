//! Per-role and joint statistics. All key-local buffers and rank tables
//! are reused. A bounded collision-checked characteristic-set table never
//! claims exhaustive distinct-list counting.
use crate::{
    Mode, Pair, Predicate, Result, ensure,
    sizes::{Degrees, List, Pages, gamma, width},
};
use std::io::Write;

const SLOTS: usize = 4096;
const LIMIT: usize = 16;
const REF: u32 = 15;

#[derive(Clone, Copy, Default)]
struct Slot {
    n: usize,
    labels: [u32; LIMIT],
}

struct Book {
    slots: Vec<Slot>,
    hits: u64,
    occupied: u64,
    bytes: u64,
}

impl Book {
    fn new() -> Result<Self> {
        let mut slots = Vec::new();
        slots.try_reserve_exact(SLOTS)?;
        slots.resize(SLOTS, Slot::default());
        Ok(Self {
            slots,
            hits: 0,
            occupied: 0,
            bytes: 4 * SLOTS as u64,
        })
    }

    fn cost(&mut self, labels: &[u32], price: u32, w: u32) -> u32 {
        if price <= REF || !(2..=LIMIT).contains(&labels.len()) {
            return price;
        }
        let mut hash = 0x811c9dc5u32;
        for &x in labels {
            hash = (hash ^ x).wrapping_mul(0x01000193);
        }
        let bucket = &mut self.slots[(hash >> 20) as usize];
        if bucket.n == 0 {
            let n = labels.len() as u32;
            bucket.n = labels.len();
            bucket.labels[..labels.len()].copy_from_slice(labels);
            self.occupied += 1;
            self.bytes += u64::from((gamma(n) + n * w).div_ceil(8));
        } else if &bucket.labels[..bucket.n] == labels {
            self.hits += 1;
        } else {
            return price;
        }
        REF
    }
}

#[derive(Clone, Copy, Default)]
struct Bin {
    keys: u64,
    mass: u64,
}

#[derive(Clone, Copy, Default)]
struct Tag {
    keys: u64,
    first: u64,
    last: u64,
}

struct Info {
    rank: u32,
    locator: u32,
    page: u32,
}

struct Role {
    side: Mode,
    labels: u32,
    info: Vec<Info>,
    pages: Pages<7>,
    thin: Pages<1>,
    book: Book,
    tags: [Tag; 16],
    fan: Vec<Bin>,
    previous: Vec<u32>,
    current: Vec<u32>,
    keys: u64,
    pairs: u64,
    mass: u64,
    shared: u64,
    max: u32,
    adjacent: u64,
    units: u64,
}

impl Role {
    fn new(roster: &[Predicate], side: Mode) -> Result<Self> {
        let n = roster.len();
        let extent = |i: usize| {
            if side == Mode::S {
                roster[i].rows
            } else {
                roster[i].objects
            }
        };
        let mut sorted = Vec::new();
        sorted.try_reserve_exact(n)?;
        sorted.extend(0..n);
        sorted.sort_unstable_by_key(|&i| (std::cmp::Reverse(extent(i)), i));
        let mut info = Vec::new();
        info.try_reserve_exact(n)?;
        info.extend((0..n).map(|i| Info {
            rank: 0,
            locator: width(extent(i) - 1),
            page: u32::MAX,
        }));
        for (rank, i) in sorted.into_iter().enumerate() {
            info[i].rank = rank as u32;
        }
        let mut fan = Vec::new();
        fan.try_reserve_exact(n + 1)?;
        fan.resize(n + 1, Bin::default());
        let mut current = Vec::new();
        let mut previous = Vec::new();
        current.try_reserve_exact(n)?;
        previous.try_reserve_exact(n)?;
        Ok(Self {
            side,
            labels: n as u32,
            info,
            pages: Pages::new(),
            thin: Pages::new(),
            book: Book::new()?,
            tags: [Tag::default(); 16],
            fan,
            previous,
            current,
            keys: 0,
            pairs: 0,
            mass: 0,
            shared: 0,
            max: 0,
            adjacent: 0,
            units: 0,
        })
    }

    fn observe(&mut self, key: u64, pairs: &[Pair]) -> u32 {
        self.current.clear();
        let mut list = List::default();
        let mut thin = List::default();
        let mut degrees = Degrees::default();
        let (mut mass, mut locators, mut tile) = (0u64, 0u32, 0u32);
        let page = self.pages.number();
        for pair in pairs {
            let d = if self.side == Mode::S { pair.s } else { pair.o };
            if d == 0 {
                continue;
            }
            let ordinal = pair.ordinal;
            let info = &mut self.info[ordinal as usize];
            self.current.push(ordinal);
            list.push(ordinal, info.rank);
            if info.rank >= 8 {
                thin.push(ordinal, info.rank);
            }
            degrees.push(list.n, d);
            self.units += u64::from(d == 1);
            mass += u64::from(d);
            locators += info.locator;
            if info.page != page {
                info.page = page;
                tile += info.locator;
            }
        }
        if list.n == 0 {
            return 0;
        }
        let d = list.n;
        let entry = &mut self.fan[d as usize];
        entry.keys += 1;
        entry.mass += mass;
        let tag = &mut self.tags[(key >> 60) as usize];
        if tag.keys == 0 {
            tag.first = key;
        }
        tag.last = key;
        tag.keys += 1;
        self.mass += mass;
        self.keys += 1;
        self.pairs += u64::from(d);
        self.max = self.max.max(d);
        if d > 1 {
            self.shared += mass;
        }
        self.adjacent += u64::from(self.current == self.previous);
        let p = self.labels;
        let auto = list.adaptive(p);
        let book = self.book.cost(&self.current, auto, width(p - 1));
        let counts = degrees.bits();
        // Local object rank advances by one per object. A subject's run
        // length instead determines the next PSO slot of that predicate.
        if self.side == Mode::S {
            tile += counts;
        }
        self.pages.push(
            key,
            d,
            [
                list.fixed(p),
                list.gaps(),
                auto,
                book,
                auto + counts,
                auto + locators,
                auto + tile,
            ],
        );
        if thin.n > 0 {
            self.thin.push(key, thin.n, [thin.adaptive(p)]);
        }
        std::mem::swap(&mut self.current, &mut self.previous);
        auto
    }

    fn close(&mut self, total: u64) -> Result<()> {
        self.pages.close();
        self.thin.close();
        ensure(
            self.mass == total && self.keys > 0 && self.max <= self.labels,
            "wrong totals",
        )
    }

    fn summary(&self, out: &mut impl Write) -> Result<()> {
        writeln!(
            out,
            "role\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            self.side.name(),
            self.labels,
            self.mass,
            self.keys,
            self.pairs,
            self.shared,
            self.max
        )?;
        Ok(())
    }

    fn details(&self, out: &mut impl Write) -> Result<()> {
        let side = self.side.name();
        for (k, entry) in self.fan.iter().enumerate() {
            if entry.keys > 0 {
                writeln!(out, "fan\t{side}\t{k}\t{}\t{}", entry.keys, entry.mass)?;
            }
        }
        for (code, tag) in self.tags.iter().enumerate() {
            if tag.keys > 0 {
                let holes = tag.last - tag.first + 1 - tag.keys;
                writeln!(
                    out,
                    "tag\t{side}\t{code}\t{}\t{}\t{}\t{holes}",
                    tag.keys, tag.first, tag.last
                )?;
            }
        }
        writeln!(
            out,
            "reuse\t{side}\t{}\t{}\t{}\t{}",
            self.adjacent, self.book.hits, self.book.occupied, self.units
        )?;
        let t = 16 * u64::from(self.labels);
        self.pages.report(
            self.side,
            [
                ("fixed", t),
                ("gap", t),
                ("adaptive", t),
                ("book", t + self.book.bytes),
                ("degree", t),
                ("locator", t),
                ("tile", t),
            ],
            out,
        )?;
        self.thin.report(self.side, [("drop8", t)], out)
    }
}

struct Joint {
    pages: Pages<2>,
    both_keys: u64,
    both_pairs: u64,
    equal_lists: u64,
}

impl Joint {
    fn observe(&mut self, key: u64, pairs: &[Pair], left: u32, right: u32, subjects: &Role) {
        // Two role bits distinguish S, O, both literal and both differential.
        let separate = 2 + left + right;
        let mut edited = separate;
        if left > 0 && right > 0 {
            self.both_keys += 1;
            let mut changes = List::default();
            for pair in pairs {
                if pair.s > 0 && pair.o > 0 {
                    self.both_pairs += 1;
                } else {
                    let p = pair.ordinal;
                    changes.push(p, subjects.info[p as usize].rank);
                }
            }
            let delta = if changes.n == 0 {
                self.equal_lists += 1;
                0
            } else {
                changes.adaptive(subjects.labels)
            };
            // Select the cheaper base, then a presence bit and an
            // optional nonempty symmetric difference in S rank space.
            edited = edited.min(2 + 1 + left.min(right) + 1 + delta);
        }
        self.pages.push(key, pairs.len() as u32, [separate, edited]);
    }
}

pub(crate) struct Census {
    subjects: Option<Role>,
    objects: Option<Role>,
    joint: Joint,
}

impl Census {
    pub(crate) fn new(roster: &[Predicate], mode: Mode) -> Result<Self> {
        let subjects = if mode == Mode::O {
            None
        } else {
            Some(Role::new(roster, Mode::S)?)
        };
        let objects = if mode == Mode::S {
            None
        } else {
            Some(Role::new(roster, Mode::O)?)
        };
        Ok(Self {
            subjects,
            objects,
            joint: Joint {
                pages: Pages::new(),
                both_keys: 0,
                both_pairs: 0,
                equal_lists: 0,
            },
        })
    }

    pub(crate) fn observe(&mut self, key: u64, pairs: &[Pair]) {
        let left = self.subjects.as_mut().map_or(0, |r| r.observe(key, pairs));
        let right = self.objects.as_mut().map_or(0, |r| r.observe(key, pairs));
        if let (Some(s), Some(_)) = (&self.subjects, &self.objects) {
            self.joint.observe(key, pairs, left, right, s);
        }
    }

    pub(crate) fn verify(&mut self, total: u64, records: u64) -> Result<()> {
        let mut n = 0u64;
        for role in self.subjects.iter_mut().chain(self.objects.iter_mut()) {
            role.close(total)?;
            n += role.pairs;
        }
        self.joint.pages.close();
        ensure(records + self.joint.both_pairs == n, "wrong totals")
    }

    pub(crate) fn summary(&self, out: &mut impl Write) -> Result<()> {
        for role in self.subjects.iter().chain(self.objects.iter()) {
            role.summary(out)?;
        }
        Ok(())
    }

    pub(crate) fn details(&self, out: &mut impl Write) -> Result<()> {
        for role in self.subjects.iter().chain(self.objects.iter()) {
            role.details(out)?;
        }
        if let (Some(s), Some(_)) = (&self.subjects, &self.objects) {
            let j = &self.joint;
            writeln!(
                out,
                "cross\t{}\t{}\t{}",
                j.both_keys, j.both_pairs, j.equal_lists
            )?;
            let table = 16 * u64::from(s.labels);
            j.pages
                .report(Mode::Dual, [("separate", table), ("edit", table)], out)?;
        }
        Ok(())
    }
}
