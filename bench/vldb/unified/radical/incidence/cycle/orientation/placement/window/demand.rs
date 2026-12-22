//! Only incoming probes can justify a reversal. Discover one gap
//! for each still unassigned destination. Register its two roles
//! separately, including an anchor with different adjacent choices.
use super::super::quote;
use super::{bad, Book, Column, Groups, Probe, Shortcuts, Table, Work};
use std::io;

pub(super) const ABSENT: u32 = u32::MAX;
#[derive(Clone, Copy)]
struct Counts {
    qty: [u32; 2],
    binding: [u32; 2],
}

pub(super) struct Demand {
    slots: Book,
    data: Table<Counts>,
    backward: usize,
}

impl Demand {
    pub fn bound(unique: usize) -> usize {
        Book::bound(unique) + size_of::<Counts>() * unique
    }
    pub fn read(trace: &[Probe], repeats: u32, n: usize) -> io::Result<Self> {
        let u = n.min(trace.len());
        let mut slots = Book::new(u);
        let mut data = Table::allocate(u);
        let mut backward = 0;
        for p in trace {
            if p.source as usize >= n || p.expected as usize >= n {
                return Err(bad());
            }
            let i = slots.intern(p.source);
            if i == data.len() {
                data.push(Counts {
                    qty: [0; 2],
                    binding: [ABSENT; 2],
                });
            }
            let mut row = data.get(i);
            row.qty[usize::from(p.backward)] += repeats;
            backward += usize::from(p.backward);
            data.set(i, row);
        }
        Ok(Self {
            slots,
            data,
            backward,
        })
    }
    pub fn backward(&self) -> usize {
        self.backward
    }
    fn assign(&mut self, slot: usize, direction: usize, id: u32) -> u32 {
        let Some(i) = self.slots.find(slot) else {
            return 0;
        };
        let mut row = self.data.get(i);
        let count = row.qty[direction];
        if count != 0 {
            assert_eq!(row.binding[direction], ABSENT);
            row.binding[direction] = id;
            self.data.set(i, row);
        }
        count
    }
    pub fn assigned(&self, p: &Probe) -> u32 {
        let i = self.slots.find(p.source as usize).unwrap();
        self.data.get(i).binding[usize::from(p.backward)]
    }
    /// The binding denotes either an instruction group or a
    /// computed answer. It always certifies a completed role.
    fn paths(
        &mut self,
        index: &Shortcuts,
        col: &Column,
        w: &mut Work,
        mut process: impl FnMut(&mut Self, &[usize], usize, &mut Work),
    ) -> usize {
        let mut count = 0;
        for i in 0..self.slots.len() {
            let row = self.data.get(i);
            if row.qty[1] == 0 || row.binding[1] != ABSENT {
                continue;
            }
            let path = index.destination(col, self.slots.key(i), w);
            process(self, path.members(), path.terminal(), w);
            count += 1;
        }
        count
    }

    pub fn discover(
        &mut self,
        index: &Shortcuts,
        col: &Column,
        w: &mut Work,
        g: &mut Groups,
    ) -> u64 {
        let mut base = 0;
        self.paths(index, col, w, |roles, path, end, w| {
            let id = g.len() as u32;
            let mut backward = 0;
            let quote = quote::Costs::evaluate(
                index,
                col,
                path,
                end,
                |x, y| {
                    let b = roles.assign(y, 1, id);
                    backward += b;
                    [roles.assign(x, 0, id), b]
                },
                w,
            );
            let cols = quote.lines();
            if quote.window > 0 {
                // A physical change cannot pay on three or fewer
                // inverse requests, even with free invalidations.
                assert!(cols.is_empty() || backward >= 4);
            }
            g.add(path[0], quote.window, cols);
            base += quote.posting;
        });
        base + self.remaining(col, w, false)
    }
    pub fn materialize(&mut self, index: &Shortcuts, col: &Column, w: &mut Work) -> usize {
        let count = self.paths(index, col, w, |roles, path, end, _| {
            for (i, &x) in path.iter().enumerate() {
                let y = path.get(i + 1).copied().unwrap_or(end);
                roles.assign(x, 0, y as u32);
                roles.assign(y, 1, x as u32);
            }
        });
        self.remaining(col, w, true);
        count
    }
    fn remaining(&mut self, col: &Column, w: &mut Work, record: bool) -> u64 {
        let mut base = 0;
        // Price outgoing-only groups through their requested fields.
        for i in 0..self.slots.len() {
            let mut row = self.data.get(i);
            if row.qty[0] != 0 && row.binding[0] == ABSENT {
                let start = w.read_bytes;
                let answer = col.get(self.slots.key(i), w) as u32;
                if record {
                    row.binding[0] = answer;
                    self.data.set(i, row);
                }
                base += u64::from(row.qty[0]) * (w.read_bytes - start);
            }
        }
        base
    }
    pub fn bytes(&self) -> usize {
        self.slots.bytes() + self.data.bytes()
    }
    pub fn traffic(&self) -> u128 {
        self.slots.traffic() + self.data.traffic()
    }
}
