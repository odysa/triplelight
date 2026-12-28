//! A single immutable predicate. All persistent state, including sorted raw
//! dictionaries, is represented in the image. No global label universe required.
use super::{edge, join::Graph, mirror, role, stripe};
const MAGIC: u64 = u64::from_le_bytes(*b"TLBID179");
const HEAD: usize = 7;

pub struct Pairs {
    pub s: Vec<u64>,
    pub o: Vec<u64>,
    pub list: Vec<(u32, u32)>,
}
impl Pairs {
    pub fn renumber(input: &[(u64, u64)]) -> Self {
        assert!(
            !input.is_empty()
                && input.len() <= 100_000_000
                && input.windows(2).all(|w| w[0] < w[1])
        );
        let mut o: Vec<_> = input.iter().map(|e| e.1).collect();
        o.sort_unstable();
        o.dedup();
        let mut s = Vec::new();
        let mut list = Vec::with_capacity(input.len());
        for &(a, b) in input {
            if s.last() != Some(&a) {
                s.push(a);
            }
            let ord = o.binary_search(&b).unwrap();
            list.push((s.len() as u32 - 1, ord as u32));
        }
        Self { s, o, list }
    }
    pub fn encode(&self, layout: u8, compressed: bool) -> Vec<u64> {
        let ns = u32::try_from(self.s.len()).unwrap();
        let no = u32::try_from(self.o.len()).unwrap();
        let data = match layout {
            0 | 1 => mirror::encode(&self.list, ns, no, layout),
            2..=5 => edge::encode(&self.list, ns, no, layout - 2),
            6 => stripe::encode(&self.list, ns, no, 0),
            _ => panic!("invalid layout"),
        };
        let labels = |ids: &[u64]| {
            if compressed {
                role::encode(ids, &mut role::Charge::default(), None)
            } else {
                ids.to_vec()
            }
        };
        let s = labels(&self.s);
        let o = labels(&self.o);
        let mut im = Vec::with_capacity(HEAD + s.len() + o.len() + data.len());
        im.extend([
            MAGIC,
            u64::from(layout) + 256 * u64::from(compressed),
            u64::from(ns) | (u64::from(no) << 32),
            self.list.len() as u64,
            s.len() as u64,
            o.len() as u64,
            data.len() as u64,
        ]);
        im.extend(s);
        im.extend(o);
        im.extend(data);
        im
    }
}

enum Ranks<'a> {
    Plain(&'a [u64]),
    Small(role::View<'a>),
}
struct Labels<'a> {
    form: Ranks<'a>,
    n: u32,
}
impl<'a> Labels<'a> {
    fn new(a: &'a [u64], n: u32, compressed: bool) -> Self {
        assert!(n > 0);
        let form = if compressed {
            Ranks::Small(role::View::new(a, n as usize))
        } else {
            assert_eq!(a.len(), n as usize);
            Ranks::Plain(a)
        };
        Self { form, n }
    }
    fn key(&self, i: u32) -> u64 {
        match &self.form {
            Ranks::Plain(a) => a[i as usize],
            Ranks::Small(z) => z.value(i as usize),
        }
    }
    fn lower(&self, t: u64) -> u32 {
        if t == 0 {
            return 0;
        }
        let pos = match &self.form {
            Ranks::Plain(a) => a.partition_point(|&x| x < t),
            Ranks::Small(z) => z.lower(t),
        };
        pos as u32
    }
    fn exact(&self, t: u64) -> Option<u32> {
        let p = self.lower(t);
        (p < self.n && self.key(p) == t).then_some(p)
    }
}
enum Local<'a> {
    Double(mirror::View<'a>),
    Single(edge::View<'a>),
    Stripe(stripe::View<'a>),
}
pub struct Table<'a> {
    s: Labels<'a>,
    o: Labels<'a>,
    body: Local<'a>,
    reader: u8,
}

impl<'a> Table<'a> {
    pub fn open(im: &'a [u64]) -> Self {
        assert!(im.len() >= HEAD && im[0] == MAGIC && im[1] < 512);
        let layout = im[1] & 255;
        let packed = im[1] >> 8 == 1;
        let (ns, no, m) = (
            im[2] as u32,
            (im[2] >> 32) as u32,
            u32::try_from(im[3]).unwrap(),
        );
        assert!(ns > 0 && ns <= m && no > 0 && no <= m && m <= 100_000_000);
        let (s, tail) = im[HEAD..].split_at(im[4] as usize);
        let (o, data) = tail.split_at(im[5] as usize);
        assert_eq!(data.len() as u64, im[6]);
        let body = match layout {
            0 | 1 => {
                let v = mirror::View::new(data);
                assert_eq!(v.shape(), (ns, no, m));
                Local::Double(v)
            }
            2..=5 => {
                let v = edge::View::new(data);
                let shape = v.shape();
                assert_eq!((shape.0, shape.1, shape.2), (ns, no, m));
                Local::Single(v)
            }
            6 => {
                let v = stripe::View::new(data);
                assert_eq!(v.shape(), (ns, no, m));
                Local::Stripe(v)
            }
            _ => panic!("bad index kind"),
        };
        Self {
            s: Labels::new(s, ns, packed),
            o: Labels::new(o, no, packed),
            body,
            reader: *crate::READER.get().unwrap_or(&0),
        }
    }
    pub fn orientation(&self) -> (bool, bool) {
        match &self.body {
            Local::Double(_) => (false, false),
            Local::Stripe(z) => {
                let (ns, no, _) = z.shape();
                (ns < no, false)
            }
            Local::Single(v) => {
                let shape = v.shape();
                (shape.3, shape.4)
            }
        }
    }
    fn roles(&self, rev: bool) -> (&Labels<'a>, &Labels<'a>) {
        if rev {
            (&self.o, &self.s)
        } else {
            (&self.s, &self.o)
        }
    }
    pub fn count(&self, rev: bool, x: u64, lo: u64, hi: u64) -> u32 {
        if lo > hi {
            return 0;
        }
        let (from, to) = self.roles(rev);
        let Some(i) = from.exact(x) else { return 0 };
        let a = to.lower(lo);
        let b = if hi == u64::MAX {
            to.n
        } else {
            to.lower(hi + 1)
        };
        if a == b {
            return 0;
        }
        match &self.body {
            Local::Double(z) => z.count(rev, i, a, b),
            Local::Single(z) => z.count(rev, i, a, b),
            Local::Stripe(z) => z.count(rev, i, a, b),
        }
    }
    pub fn scan(&self, rev: bool, x: u64, lo: u64, hi: u64, mut f: impl FnMut(u64) -> bool) {
        if lo > hi {
            return;
        }
        let (from, to) = self.roles(rev);
        let Some(i) = from.exact(x) else { return };
        let a = to.lower(lo);
        let b = if hi == u64::MAX {
            to.n
        } else {
            to.lower(hi + 1)
        };
        if a >= b {
            return;
        }
        if self.reader & 1 != 0
            && let Ranks::Small(z) = &to.form
        {
            let mut cursor = z.cursor();
            self.read(rev, i, a, b, |p| f(cursor.value(p as usize)));
        } else {
            self.read(rev, i, a, b, |p| f(to.key(p)));
        }
    }
    fn read(&self, rev: bool, i: u32, a: u32, b: u32, emit: impl FnMut(u32) -> bool) {
        match &self.body {
            Local::Double(z) => z.visit(rev, i, a, b, emit),
            Local::Stripe(z) => z.visit(rev, i, a, b, emit),
            Local::Single(z) if self.reader & 2 != 0 => z.visit(rev, i, a, b, emit),
            Local::Single(z) => z.scalar(rev, i, a, b, emit),
        }
    }
}
impl Graph for Table<'_> {
    fn degree(&self, rev: bool, x: u64) -> u32 {
        let Some(p) = self.roles(rev).0.exact(x) else {
            return 0;
        };
        match &self.body {
            Local::Double(z) => z.degree(rev, p),
            Local::Single(z) => z.degree(rev, p),
            Local::Stripe(z) => z.degree(rev, p),
        }
    }
    fn visit(&self, rev: bool, x: u64, lo: u64, f: impl FnMut(u64) -> bool) {
        self.scan(rev, x, lo, u64::MAX, f);
    }
}
pub mod project;
