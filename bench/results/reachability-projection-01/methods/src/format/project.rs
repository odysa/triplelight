//! Query-local domain reduction on one immutable predicate.
//! These two columns are both strictly increasing in raw term order.
use super::{Graph, Local, Table};
use std::cell::Cell;
use std::io::{Read, Write};

const MISSING: u32 = u32::MAX;

pub struct Bridge(Vec<[u32; 2]>);
impl Bridge {
    pub fn len(&self) -> usize {
        self.0.len()
    }
    pub fn build(g: &Table<'_>) -> Self {
        let mut both = Vec::new();
        let (mut s, mut o) = (0, 0);
        while s < g.s.n && o < g.o.n {
            let a = g.s.key(s);
            let b = g.o.key(o);
            if a == b {
                // A shared term with just a loop on either side cannot
                // carry a nontrivial simple path or cycle.
                let useful = |rev: bool, x: u32, same: u32| {
                    let mut keep = false;
                    g.read(rev, x, 0, g.roles(rev).1.n, |v| {
                        keep = v != same;
                        !keep
                    });
                    keep
                };
                if useful(false, s, o) && useful(true, o, s) {
                    both.push([s, o]);
                }
            }
            if a <= b {
                s += 1;
            }
            if b <= a {
                o += 1;
            }
        }
        Self(both)
    }
    pub fn write(&self, w: &mut impl Write) {
        for pair in &self.0 {
            for z in pair {
                w.write_all(&z.to_le_bytes()).unwrap();
            }
        }
    }
    pub fn load(n: usize, r: &mut impl Read) -> Self {
        let mut ids = vec![[0; 2]; n];
        for pair in &mut ids {
            for v in pair {
                let mut b = [0; 4];
                r.read_exact(&mut b).unwrap();
                *v = u32::from_le_bytes(b);
                assert_ne!(*v, MISSING);
            }
        }
        assert!(
            ids.windows(2)
                .all(|w| w[0][0] < w[1][0] && w[0][1] < w[1][1])
        );
        Self(ids)
    }
}

// A bridge has the largest low word in its interval. Extra endpoints
// receive increasing low words in the gap before the next bridge.
fn code(bridges_before: usize, extra: u32) -> u64 {
    (bridges_before as u64) << 32 | u64::from(extra)
}
#[derive(Clone, Copy)]
struct Endpoint {
    raw: u64,
    token: u64,
    rank: [u32; 2],
    uses: u8,
}

pub struct Domain<'a> {
    table: &'a Table<'a>,
    both: &'a [[u32; 2]],
    ends: Vec<Endpoint>,
    flip: bool,
    leap: bool,
    reads: Cell<u64>,
    degrees: Cell<u64>,
    labels: Cell<u64>,
}

impl<'a> Domain<'a> {
    pub fn prepare(
        table: &'a Table<'a>,
        b: &'a Bridge,
        flip: bool,
        leap: bool,
        requests: &[(u64, u64)],
    ) -> Self {
        let mut ends = Vec::new();
        for &(s, t) in requests {
            for (x, role) in [(s, usize::from(flip)), (t, usize::from(!flip))] {
                match ends.binary_search_by_key(&x, |e: &Endpoint| e.raw) {
                    Ok(n) => ends[n].uses |= 1 << role,
                    Err(n) => ends.insert(
                        n,
                        Endpoint {
                            raw: x,
                            token: 0,
                            rank: [MISSING; 2],
                            uses: 1 << role,
                        },
                    ),
                }
            }
        }
        assert!(ends.len() < MISSING as usize);
        let both = &b.0[..];
        for (n, e) in ends.iter_mut().enumerate() {
            let v = e.raw;
            let s = table.s.lower(v);
            let j = both.partition_point(|&[a, _]| a < s);
            let in_s = s < table.s.n && table.s.key(s) == v;
            if in_s && j < both.len() && both[j][0] == s {
                e.token = code(j, MISSING);
                continue;
            }
            e.token = code(j, n as u32);
            if in_s && e.uses & 1 != 0 {
                e.rank[0] = s;
            }
            if e.uses & 2 != 0
                && let Some(o) = table.o.exact(v)
            {
                e.rank[1] = o;
            }
        }
        Self {
            table,
            both,
            ends,
            flip,
            leap,
            degrees: Cell::default(),
            reads: Cell::default(),
            labels: Cell::default(),
        }
    }
    fn token(&self, x: u64) -> u64 {
        self.ends[self.ends.binary_search_by_key(&x, |e| e.raw).unwrap()].token
    }
    pub fn local(&self, pairs: &[(u64, u64)]) -> Vec<(u64, u64)> {
        pairs
            .iter()
            .map(|&(s, t)| (self.token(s), self.token(t)))
            .collect()
    }
    pub fn stats(&self) -> (u64, u64, u64) {
        (
            self.reads.get(),
            self.labels.get(),
            (self.ends.capacity() * std::mem::size_of::<Endpoint>()) as u64,
        )
    }
    fn rank(&self, role: usize, id: u64) -> u32 {
        if id as u32 == MISSING {
            self.both[(id >> 32) as usize][role]
        } else {
            self.ends[id as u32 as usize].rank[role]
        }
    }
    fn first(&self, k: usize, lo: u64) -> u32 {
        let from_bridge = self
            .both
            .get((lo >> 32) as usize)
            .map_or(MISSING, |entry| entry[k]);
        let from_extra = self
            .ends
            .iter()
            .find(|e| e.token >= lo && e.rank[k] != MISSING)
            .map_or(MISSING, |e| e.rank[k]);
        from_bridge.min(from_extra)
    }
    fn limit(&self, k: usize) -> u32 {
        let a = self.both.last().map(|pair| pair[k]);
        let b = self
            .ends
            .iter()
            .rev()
            .map(|e| e.rank[k])
            .find(|&r| r != MISSING);
        a.max(b).map_or(0, |v| v + 1)
    }

    fn key_or_next(&self, k: usize, q: u32) -> Result<u64, u32> {
        let j = self.both.partition_point(|pair| pair[k] < q);
        let bridge = self.both.get(j).map_or(MISSING, |pair| pair[k]);
        if bridge == q {
            return Ok(code(j, MISSING));
        }
        if let Some(e) = self
            .ends
            .iter()
            .find(|e| e.rank[k] != MISSING && e.rank[k] >= q)
        {
            if e.rank[k] == q {
                Ok(e.token)
            } else {
                Err(e.rank[k].min(bridge))
            }
        } else {
            Err(bridge)
        }
    }
    pub fn contains(&self, x: u64, y: u64) -> bool {
        let r = self.flip;
        let src = self.rank(r as usize, x);
        let dst = self.rank((!r) as usize, y);
        if src == MISSING || dst == MISSING {
            return false;
        }
        self.reads.set(self.reads.get() + 1);
        (match &self.table.body {
            Local::Double(z) => z.count(r, src, dst, dst + 1),
            Local::Single(z) => z.count(r, src, dst, dst + 1),
            Local::Stripe(z) => z.count(r, src, dst, dst + 1),
        }) != 0
    }
    pub fn edge_mask(&self, pairs: &[(u64, u64)]) -> Vec<bool> {
        pairs.iter().map(|&(x, y)| self.contains(x, y)).collect()
    }
}
impl Graph for Domain<'_> {
    fn degree(&self, rev: bool, x: u64) -> u32 {
        let mut n = 0;
        self.visit(rev, x, 0, |_| {
            n += 1;
            true
        });
        n
    }
    fn visit(&self, rev: bool, x: u64, lo: u64, mut f: impl FnMut(u64) -> bool) {
        let r = rev ^ self.flip;
        let i = self.rank(r as usize, x);
        if i == MISSING {
            return;
        }
        let k = (!r) as usize;
        let mut start = self.first(k, lo);
        let upper = self.limit(k);
        while start < upper {
            self.reads.set(self.reads.get() + 1);
            let mut next = MISSING;
            self.table.read(r, i, start, upper, |v| {
                self.labels.set(self.labels.get() + 1);
                match self.key_or_next(k, v) {
                    Ok(token) => f(token),
                    Err(bound) if self.leap => {
                        next = bound;
                        false
                    }
                    Err(_) => true,
                }
            });
            debug_assert!(next > start);
            start = next;
        }
    }
}

impl Domain<'_> {
    pub fn meta(&self) -> u64 {
        self.degrees.get()
    }
    fn row_degree(&self, rev: bool, x: u64) -> u32 {
        let r = rev ^ self.flip;
        let id = self.rank(r as usize, x);
        if id == MISSING {
            return 0;
        }
        self.degrees.set(self.degrees.get() + 1);
        match &self.table.body {
            Local::Double(z) => z.degree(r, id),
            Local::Single(z) => z.degree(r, id),
            Local::Stripe(z) => z.degree(r, id),
        }
    }
    // A relation without an interior vertex needs only one row per root.
    pub fn terminal(&self, pairs: &[(u64, u64)], choose: bool) -> Vec<bool> {
        assert!(self.both.is_empty());
        let total = |rev: bool| -> u64 {
            self.ends
                .iter()
                .map(|e| self.row_degree(rev, e.token) as u64)
                .sum()
        };
        let rev = choose && total(true) < total(false);
        let mut out = vec![false; pairs.len()];
        for e in &self.ends {
            self.visit(rev, e.token, 0, |other| {
                let hit = if rev {
                    (other, e.token)
                } else {
                    (e.token, other)
                };
                for (slot, p) in pairs.iter().enumerate() {
                    if *p == hit {
                        out[slot] = true;
                    }
                }
                true
            });
        }
        out
    }
}
