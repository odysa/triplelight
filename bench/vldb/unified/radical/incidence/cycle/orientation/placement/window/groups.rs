//! Materialize only the incidences of positive offers. Pay for
//! renumbering all their physical lines into the residual network.
use super::{line_count, network, Book, Table, STRIDE};

#[derive(Clone, Copy)]
struct Offer {
    gain: u64,
    start: usize,
    anchor: u32,
    count: u32,
}

pub(super) struct Groups {
    offers: Table<Offer>,
    links: Table<u32>,
}

pub(super) struct Limits {
    pub groups: usize,
    pub moving: usize,
    pub links: usize,
    pub lines: usize,
}

impl Limits {
    pub fn new(n: usize, incoming: usize, repeats: u32) -> Self {
        let groups = n.min(incoming);
        let moving = groups.min(n / 3).min(incoming * repeats as usize / 4);
        let links = 2 * n.min(STRIDE * moving);
        let lines = links.min(line_count(n));
        Self {
            groups,
            moving,
            links,
            lines,
        }
    }
    pub fn bound(&self) -> usize {
        size_of::<Offer>() * self.groups + 4 * self.links + Book::bound(self.lines)
    }
}

impl Groups {
    pub fn new(cap: &Limits) -> Self {
        Self {
            offers: Table::allocate(cap.groups),
            links: Table::allocate(cap.links),
        }
    }
    pub fn len(&self) -> usize {
        self.offers.len()
    }
    pub fn add(&mut self, anchor: usize, gain: u64, lines: &[usize]) {
        let start = self.links.len();
        if gain > 0 {
            for &line in lines {
                self.links.push(line as u32);
            }
        }
        self.offers.push(Offer {
            gain,
            start,
            anchor: anchor as u32,
            count: (self.links.len() - start) as u32,
        });
    }
    pub fn solve(&mut self, limit: &Limits, independent: bool) -> (network::Result, Book) {
        let mut lines = Book::new(limit.lines.min(self.links.len()));
        for i in 0..self.links.len() {
            let ordinal = lines.intern(self.links.get(i));
            self.links.set(i, ordinal as u32);
        }
        let mut problem = network::Closure::bounded(self.len(), lines.len(), self.links.len());
        let mut list = [0; STRIDE * 2];
        for i in 0..self.len() {
            let g = self.offers.get(i);
            let used = &mut list[..g.count as usize];
            for (j, slot) in used.iter_mut().enumerate() {
                *slot = self.links.get(g.start + j) as usize;
            }
            problem.offer(i, g.gain, used);
        }
        (problem.solve(independent), lines)
    }
    pub fn collect(&self, id: usize, owners: &mut Table<usize>, dirty: &mut Table<bool>) {
        let g = self.offers.get(id);
        if g.count != 0 {
            owners.push(g.anchor as usize);
            for j in 0..g.count as usize {
                dirty.set(self.links.get(g.start + j) as usize, true);
            }
        }
    }
    pub fn bytes(&self) -> usize {
        self.offers.bytes() + self.links.bytes()
    }
    pub fn traffic(&self) -> u128 {
        self.offers.traffic() + self.links.traffic()
    }
}
