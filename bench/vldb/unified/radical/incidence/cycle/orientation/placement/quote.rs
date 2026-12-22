//! Prices from the actual packed probes of one canonical group.
//! An incoming request belongs to the group containing the source
//! of that edge, including a request at a terminal mark.
use super::{Column, Shortcuts, Work, STRIDE};

pub(super) struct Quote {
    pub posting: u64,
    pub subject: u64,
    pub tagged: u64,
    pub gain: u64,
    pub window: u64,
    #[cfg(feature = "directory")]
    pub direction: [u64; 2],
    lines: [usize; 2 * STRIDE],
    count: usize,
}

impl Quote {
    pub fn lines(&self) -> &[usize] {
        &self.lines[..self.count]
    }
    fn fragment(&mut self, index: usize) {
        let line = index / 8;
        if !self.lines().contains(&line) {
            self.lines[self.count] = line;
            self.count += 1;
        }
    }
}

pub(super) struct Costs {
    terminal: usize,
    short: bool,
    p: [u64; STRIDE],
    m: [u64; STRIDE + 1],
    jump: u64,
    sum: u64,
}

impl Costs {
    fn collect(
        lookup: &Shortcuts,
        col: &Column,
        path: &[usize],
        terminal: usize,
        w: &mut Work,
    ) -> Self {
        let mut p = [0; STRIDE];
        let mut m = [0; STRIDE + 1];
        let k = path.len();
        let short = path[0] == terminal;
        for (i, &x) in path.iter().enumerate() {
            let start = w.read_bytes;
            col.get(x, w);
            p[i] = w.read_bytes - start;
            let before = w.read_bytes;
            let _ = lookup.mark(x, w);
            m[i] = w.read_bytes - before;
        }
        let mut jump = 0;
        if !short {
            let start = w.read_bytes;
            let mask = lookup.mark(terminal, w).expect("validated terminal");
            m[k] = w.read_bytes - start;
            let before = w.read_bytes;
            assert_eq!(lookup.anchor(terminal, mask, w), path[0]);
            jump = w.read_bytes - before;
        }
        Self {
            terminal,
            short,
            p,
            m,
            jump,
            sum: p[..k].iter().sum(),
        }
    }

    /// Columns are read again on discovery of the first unvisited
    /// source. The cost depends on physical direction on the return.
    fn first(&self, path: &[usize]) -> [u64; 2] {
        let t = (0..path.len()).min_by_key(|&i| path[i]).unwrap();
        let k = path.len();
        if self.short {
            return [self.sum + self.m[..k].iter().sum::<u64>(); 2];
        }
        if t == 0 {
            return [self.m[0]; 2];
        }
        let fixed = self.jump + self.m[k];
        [
            fixed + self.p[t..k].iter().sum::<u64>() + self.m[t..k].iter().sum::<u64>(),
            fixed + self.p[1..=t].iter().sum::<u64>() + self.m[1..=t].iter().sum::<u64>(),
        ]
    }

    fn costs(&self, i: usize, k: usize) -> [u64; 5] {
        let t = (i + 1) % k;
        let forward = self.p[i];
        let ring = self.sum + self.m[..k].iter().sum::<u64>();
        if self.short {
            return [
                forward,
                ring,
                ring,
                self.m[t] + self.p[t] + self.m[i],
                self.m[t],
            ];
        }
        let backward = self.sum + self.jump + self.m[i + 1..=k].iter().sum::<u64>();
        let after = if i == 0 {
            ring + self.m[k]
        } else {
            self.sum + self.jump + self.m[k] + self.m[1..=i].iter().sum::<u64>()
        };
        if t == 0 {
            [
                forward,
                backward,
                after,
                self.m[k] + self.jump + self.p[0],
                0,
            ]
        } else {
            let previous = if i == 0 {
                self.m[k] + self.jump
            } else {
                self.m[i]
            };
            [
                forward,
                backward,
                after,
                self.m[t] + self.p[t] + previous,
                self.m[t],
            ]
        }
    }
    pub(super) fn evaluate(
        lookup: &Shortcuts,
        col: &Column,
        path: &[usize],
        terminal: usize,
        mut frequency: impl FnMut(usize, usize) -> [u32; 2],
        w: &mut Work,
    ) -> Quote {
        let k = path.len();
        let c = Costs::collect(lookup, col, path, terminal, w);
        let [f0, f1] = c.first(path);
        let gather = c.sum + c.m[1..=k].iter().sum::<u64>();
        let width = (usize::BITS - (col.len() - 1).leading_zeros()) as usize;
        let mut q = Quote {
            posting: 0,
            subject: 0,
            tagged: 0,
            gain: 0,
            window: 0,
            #[cfg(feature = "directory")]
            direction: [0; 2],
            lines: [0; 2 * STRIDE],
            count: 0,
        };
        let (mut extra, mut requests, mut writes) = (0, 0, 0u64);
        for (i, &x) in path.iter().enumerate() {
            let next = path.get(i + 1).copied().unwrap_or(c.terminal);
            let [f, b] = frequency(x, next).map(u64::from);
            let [out, back, turned_out, turned_back, repeat] = c.costs(i, k);
            q.posting += f * out + b * back;
            q.subject += f * turned_out + b * turned_back;
            extra += b * repeat;
            requests += f + b;
            if k > 2 {
                let new = match i {
                    0 => path[k - 1],
                    1 => terminal,
                    _ => path[i - 1],
                };
                let bit = width * x;
                let change = ((new ^ next) as u128) << (bit % 64);
                if change as u64 != 0 {
                    q.fragment(bit / 64);
                    writes += 1;
                }
                if change >> 64 != 0 {
                    q.fragment(bit / 64 + 1);
                    writes += 1;
                }
            }
        }
        // Two field overwrites, each reading the old fragments. One
        // 8-byte store and dirty-map load per changed fragment each way.
        // A known finite trace can carry its own directions. It only
        // gathers the chosen paths from their known origins, paying an
        // 8-byte owner entry and one store per changed fragment each way.
        let change = if k > 2 {
            2 * (8 + gather + c.sum + 8 * writes)
        } else {
            0
        };
        q.window = q.posting.saturating_sub(q.subject + change);
        let movement = if k > 2 { 2 * c.sum + 32 * writes } else { 0 };
        let original = q.posting + 8 * requests + extra;
        let turned = q.subject + 8 * requests;
        q.tagged = original + 2 * (f0 + gather) + 8 * u64::from(k > 2);
        q.gain = (original + f0).saturating_sub(turned + f1 + movement + 16 * k as u64);
        q.subject += f0 + f1 + 2 * gather + movement;
        #[cfg(feature = "directory")]
        {
            q.direction = [
                q.posting + extra + 2 * (f0 + gather),
                q.subject + 16 * k as u64,
            ];
        }
        q
    }
}
