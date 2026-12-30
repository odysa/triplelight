//! A hot digit followed by a compact, reversible LSD radix sort of
//! exception labels. Final addresses use the existing posting ends.
mod level;
mod unpack;
use crate::{
    base::{Axes, Relation},
    lanes::width,
    top,
    wire::{Reader, smalls, words},
};
use level::Level;

struct Roots {
    labels: Vec<usize>,
    offsets: [usize; 8],
}
impl Roots {
    fn new(a: &Axes, d: usize) -> Self {
        let mut labels = top(a, (1 << d) - 1);
        labels.sort_unstable();
        let mut offsets = [0; 8];
        for (i, &g) in labels.iter().enumerate() {
            offsets[i + 1] = offsets[i] + a.degree(g);
        }
        Self { labels, offsets }
    }
    fn count(&self) -> usize {
        self.offsets[self.labels.len()]
    }
    fn classify(&self, g: usize) -> Result<usize, usize> {
        self.labels.binary_search(&g)
    }
    fn lift(&self, mut k: usize) -> usize {
        for &v in &self.labels {
            if v <= k {
                k += 1;
            } else {
                break;
            }
        }
        k
    }
}

#[derive(Default)]
struct Events {
    ids: Vec<u32>,
    starts: Vec<u64>,
}
impl Events {
    fn build(a: &Axes, digits: &[u16], k: usize) -> Self {
        let mut out = Self::default();
        let mut previous = None;
        let mut seen = 0u32;
        for (b, packet) in digits.chunks(64).enumerate() {
            let incoming = seen;
            let mut starts = 0;
            let mut active = false;
            for (lane, &digit) in packet.iter().enumerate() {
                let s = a.s(b * 64 + lane);
                if previous != Some(s) {
                    seen = 0;
                    starts |= 1 << lane;
                    previous = Some(s);
                }
                if digit > 0 {
                    active |= seen != 0;
                    seen |= 1 << (digit - 1);
                }
            }
            if active {
                out.ids.push(((b as u32) << k) | incoming);
                out.starts.push(starts);
            }
        }
        out
    }
    fn charge(&self) -> usize {
        self.ids.len() * 12 + 4 * (self.ids.len() & 1)
    }
    fn write(&self, out: &mut Vec<u8>) {
        smalls(out, &self.ids);
        out.resize(out.len().next_multiple_of(8), 0);
        words(out, &self.starts);
    }
    fn reload(r: &mut Reader<'_>, len: usize) -> Self {
        let ids = (0..len).map(|_| r.small()).collect();
        if len & 1 != 0 {
            assert_eq!(r.small(), 0);
        }
        let mut starts = vec![0; len];
        r.copy_words(&mut starts);
        Self { ids, starts }
    }
}

fn magic(n: usize) -> u64 {
    u64::from_le_bytes(if n <= 65536 {
        *b"TLSLSD01"
    } else {
        *b"TLSLSD02"
    })
}

pub(super) struct Matrix<'a> {
    a: &'a Axes,
    roots: Roots,
    levels: Vec<Level>,
    events: Events,
}
impl<'a> Matrix<'a> {
    pub(super) fn build(r: &'a Relation, d: usize) -> Self {
        let a = &r.axes;
        assert!(((d == 2 && a.len() <= 300_000_000) || (d == 3 && a.len() < 1 << 25)));
        let roots = Roots::new(a, d);
        let tail = a.len() - roots.count();
        let rem = width(a.groups() - roots.labels.len());
        let mut levels = Vec::with_capacity(1 + rem.div_ceil(d));
        let mut root = Vec::with_capacity(a.len());
        let mut work = Vec::with_capacity(tail);
        for x in 0..a.len() {
            let g = r.label(x);
            root.push(match roots.classify(g) {
                Ok(t) => (t + 1) as u16,
                Err(t) => {
                    work.push((g - t) as u32);
                    0
                }
            });
        }
        levels.push(Level::build(a.len(), d, root.iter().map(|&x| x as usize)));
        let events = Events::build(a, &root, roots.labels.len());
        drop(root);
        assert_eq!(work.len(), tail);
        let mut scratch = vec![0u32; tail];
        for shift in (0..rem).step_by(d) {
            let bits = d.min(rem - shift);
            let digit = |x: u32| (x as usize >> shift) & ((1 << bits) - 1);
            let level = Level::build(tail, bits, work.iter().map(|&x| digit(x)));
            let mut offsets: [usize; 8] = std::array::from_fn(|i| level.start(i));
            for &x in &work {
                let slot = &mut offsets[digit(x)];
                scratch[*slot] = x;
                *slot += 1;
            }
            std::mem::swap(&mut work, &mut scratch);
            levels.push(level);
        }
        assert!(work.is_sorted());
        Self {
            a,
            roots,
            levels,
            events,
        }
    }
    pub(super) fn stats(&self) -> [usize; 5] {
        let [root, mut rank] = self.levels[0].charges();
        let mut payload = 0;
        for level in &self.levels[1..] {
            let [p, r] = level.charges();
            payload += p;
            rank += r;
        }
        [16, root, rank, self.events.charge(), payload]
    }
    pub(super) fn resident(&self) -> usize {
        size_of::<Self>()
            + self.roots.labels.capacity() * size_of::<usize>()
            + self.levels.capacity() * size_of::<Level>()
            + self.levels.iter().map(Level::heap).sum::<usize>()
            + self.events.ids.capacity() * 4
            + self.events.starts.capacity() * 8
    }
    pub(super) fn edge_levels(&self) -> usize {
        self.levels.iter().map(Level::len).sum()
    }
    pub(super) fn depth(&self) -> usize {
        self.levels.len()
    }
    pub(super) fn enrolled(&self) -> usize {
        self.events.ids.len()
    }
    pub(super) fn root_count(&self) -> usize {
        self.roots.count()
    }
    pub(super) fn encode(&self) -> Vec<u8> {
        let bytes = self.stats().iter().sum();
        let mut out = Vec::with_capacity(bytes);
        words(&mut out, &[magic(self.a.len())]);
        smalls(
            &mut out,
            &[self.levels[0].width() as u32, self.events.ids.len() as u32],
        );
        for level in &self.levels {
            level.write(&mut out);
        }
        self.events.write(&mut out);
        assert_eq!(out.len(), bytes);
        out
    }
    // Accept only hash-pinned output of the offline encoder.
    pub(super) fn reload(a: &'a Axes, bytes: &[u8]) -> Self {
        let r = &mut Reader(bytes);
        assert_eq!(r.word(), magic(a.len()));
        let d = r.small() as usize;
        let active = r.small() as usize;
        assert!(
            ((d == 2 && a.len() <= 300_000_000) || (d == 3 && a.len() < 1 << 25))
                && active <= a.len().div_ceil(64)
        );
        let roots = Roots::new(a, d);
        let tail = a.len() - roots.count();
        let rem = width(a.groups() - roots.labels.len());
        let mut levels = Vec::with_capacity(1 + rem.div_ceil(d));
        levels.push(Level::reload(r, a.len(), d));
        assert_eq!(levels[0].start(1), tail);
        for shift in (0..rem).step_by(d) {
            levels.push(Level::reload(r, tail, d.min(rem - shift)));
        }
        let events = Events::reload(r, active);
        assert!(r.0.is_empty());
        Self {
            a,
            roots,
            levels,
            events,
        }
    }
    fn label(&self, x: usize) -> usize {
        let root = &self.levels[0];
        let t = root.digit(x);
        if t > 0 {
            return self.roots.labels[t - 1];
        }
        let mut pos = root.rank(0, x);
        let mut g = 0;
        for (i, level) in self.levels[1..].iter().enumerate() {
            let v = level.digit(pos);
            g |= v << (i * root.width());
            if i + 2 < self.levels.len() {
                pos = level.start(v) + level.rank(v, pos);
            }
        }
        self.roots.lift(g)
    }
    fn slot(&self, g: usize, j: usize) -> usize {
        let root = &self.levels[0];
        let t = match self.roots.classify(g) {
            Ok(k) => return root.select(k + 1, j),
            Err(t) => t,
        };
        let mut pos = self.a.offset(g) - self.roots.offsets[t] + j;
        for (i, level) in self.levels[1..].iter().enumerate().rev() {
            let digit = ((g - t) >> (i * root.width())) & ((1 << level.width()) - 1);
            pos = level.select(digit, pos - level.start(digit));
        }
        root.select(0, pos)
    }
    fn rank(&self, g: usize, x: usize) -> usize {
        let root = &self.levels[0];
        let t = match self.roots.classify(g) {
            Ok(k) => return root.rank(k + 1, x),
            Err(t) => t,
        };
        let mut pos = root.rank(0, x);
        for (i, level) in self.levels[1..].iter().enumerate() {
            let digit = ((g - t) >> (i * root.width())) & ((1 << level.width()) - 1);
            pos = level.start(digit) + level.rank(digit, pos);
        }
        pos - (self.a.offset(g) - self.roots.offsets[t])
    }
}
