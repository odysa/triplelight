//! Page boundaries are fixed in the original subject ID space. All values
//! for one subject are in one page, even when a PSO batch splits its run.
//! Pages with few holes cost four bytes per slot. Sparse and multivalued
//! pages use two more bytes per edge to identify the subject within the page.
use super::TermId;

const SHIFT: u32 = 12;
const MASK: u64 = (1 << SHIFT) - 1;

pub(super) fn page_number(s: TermId) -> u64 {
    s.0 >> SHIFT
}

pub(super) struct Page {
    id: u64,
    first: u16,
    offsets: Box<[u16]>,
    codes: Box<[u32]>,
}

/// A page under construction has exactly one offset and code per edge.
/// Density and uniqueness can only be decided when its last run is complete.
#[derive(Default)]
pub(super) struct Builder {
    offsets: Vec<u16>,
    codes: Vec<u32>,
    id: u64,
    multi: bool,
}

impl Builder {
    pub(super) fn crosses(&self, s: TermId) -> bool {
        !self.codes.is_empty() && self.id != page_number(s)
    }

    pub(super) fn push(&mut self, s: TermId, code: u32) {
        self.id = page_number(s);
        let offset = (s.0 & MASK) as u16;
        self.multi |= self.offsets.last() == Some(&offset);
        self.offsets.push(offset);
        self.codes.push(code);
    }

    pub(super) fn len(&self) -> usize {
        self.codes.len()
    }

    pub(super) fn finish(&mut self) -> Page {
        let first = self.offsets[0];
        let span = usize::from(self.offsets[self.len() - 1] - first) + 1;
        let (offsets, codes) = if !self.multi && span * 4 <= self.len() * 6 {
            let mut data = vec![0; span];
            for (&offset, &code) in self.offsets.iter().zip(&self.codes) {
                data[usize::from(offset - first)] = code;
            }
            (Box::default(), data.into_boxed_slice())
        } else {
            (self.offsets.as_slice().into(), self.codes.as_slice().into())
        };
        self.offsets.clear();
        self.codes.clear();
        self.multi = false;
        Page {
            id: self.id,
            first,
            offsets,
            codes,
        }
    }
}

impl Page {
    pub(super) fn empty(id: u64) -> Self {
        Self {
            id,
            first: 0,
            offsets: Box::default(),
            codes: Box::default(),
        }
    }

    pub(super) fn bytes(&self) -> usize {
        size_of::<Self>() + 4 * self.codes.len() + 2 * self.offsets.len()
    }

    pub(super) fn view(&self) -> View<'_> {
        View {
            id: self.id,
            first: self.first,
            offsets: &self.offsets,
            codes: &self.codes,
        }
    }
}

#[derive(Clone, Copy)]
pub(super) struct View<'a> {
    pub(super) id: u64,
    first: u16,
    offsets: &'a [u16],
    codes: &'a [u32],
}

pub(super) fn split_direct(base: TermId, codes: &[u32]) -> Vec<View<'_>> {
    let mut out = Vec::with_capacity(1 + (codes.len() >> SHIFT));
    let mut i = 0;
    while i < codes.len() {
        let s = TermId(base.0 + i as u64);
        let first = (s.0 & MASK) as u16;
        let end = (i + (1 << SHIFT) - usize::from(first)).min(codes.len());
        out.push(View {
            id: page_number(s),
            first,
            offsets: &[],
            codes: &codes[i..end],
        });
        i = end;
    }
    out
}

impl<'a> View<'a> {
    /// Consume one subject run, ignoring unoccupied slots of a dense page.
    fn next(&mut self) -> Option<(u16, &'a [u32])> {
        if let Some(&offset) = self.offsets.first() {
            let mut end = 1;
            while self.offsets.get(end) == Some(&offset) {
                end += 1;
            }
            self.offsets = &self.offsets[end..];
            let (head, rest) = self.codes.split_at(end);
            self.codes = rest;
            return Some((offset, head));
        }
        while !self.codes.is_empty() {
            let offset = self.first;
            self.first += 1;
            let (head, rest) = self.codes.split_at(1);
            self.codes = rest;
            if head[0] != 0 {
                return Some((offset, head));
            }
        }
        None
    }

    pub(super) fn edges(self) -> impl Iterator<Item = (TermId, u32)> + 'a {
        self.codes
            .iter()
            .copied()
            .enumerate()
            .filter_map(move |(i, code)| {
                if code == 0 {
                    return None;
                }
                let offset = if self.offsets.is_empty() {
                    self.first + i as u16
                } else {
                    self.offsets[i]
                };
                Some((TermId((self.id << SHIFT) | u64::from(offset)), code))
            })
    }
}

/// Two subject pages whose intersection can be folded independently.
pub struct ColumnJoin<'a>(View<'a>, View<'a>);

pub(super) fn intersect<'a>(a: &[View<'a>], b: &[View<'a>]) -> Vec<ColumnJoin<'a>> {
    let mut it = b.iter().peekable();
    let mut out = Vec::with_capacity(a.len().min(b.len()));
    for &left in a {
        while it.peek().is_some_and(|r| r.id < left.id) {
            it.next();
        }
        if let Some(&right) = it.next_if(|r| r.id == left.id) {
            out.push(ColumnJoin(left, right));
        }
        if it.peek().is_none() {
            break;
        }
    }
    out
}

impl ColumnJoin<'_> {
    /// For each subject, reduce its values once and merge the resulting
    /// contribution into every matching key. Requires an associative merge
    /// with T::default() as identity and independent accumulator lanes.
    pub fn fold<T: Copy + Default>(
        &self,
        lanes: &mut [T],
        add: &impl Fn(&mut T, usize),
        merge: &impl Fn(&mut T, T),
    ) {
        let (mut a, mut b) = (self.0, self.1);
        if a.offsets.is_empty() && b.offsets.is_empty() {
            let start = a.first.max(b.first);
            let lhs = a
                .codes
                .get(usize::from(start - a.first)..)
                .unwrap_or_default();
            let rhs = b
                .codes
                .get(usize::from(start - b.first)..)
                .unwrap_or_default();
            for (&k, &v) in lhs.iter().zip(rhs) {
                if k != 0 && v != 0 {
                    add(&mut lanes[k as usize], v as usize);
                }
            }
            return;
        }
        let (mut left, mut right) = (a.next(), b.next());
        while let (Some((x, keys)), Some((y, values))) = (left, right) {
            if x == y {
                let mut sum = T::default();
                for &v in values {
                    add(&mut sum, v as usize);
                }
                for &k in keys {
                    merge(&mut lanes[k as usize], sum);
                }
            }
            if x <= y {
                left = a.next();
            }
            if y <= x {
                right = b.next();
            }
        }
    }
}
