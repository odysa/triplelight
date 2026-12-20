//! Page boundaries are fixed in the original subject ID space. All values
//! for one subject are in one page, even when a PSO batch splits its run.
//! Pages with few holes cost four bytes per slot. Sparse and multivalued
//! pages use two more bytes per edge to identify the subject within the page.
use super::{TermId, patch::Updates};

const SHIFT: u32 = 12;
const MASK: u64 = (1 << SHIFT) - 1;

fn page_number(s: TermId) -> u64 {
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
    id: u64,
    first: u16,
    offsets: &'a [u16],
    codes: &'a [u32],
}

pub(super) fn split_direct(base: TermId, codes: &[u32]) -> impl Iterator<Item = View<'_>> {
    let mut i = 0;
    std::iter::from_fn(move || {
        if i == codes.len() {
            return None;
        }
        let s = TermId(base.0 + i as u64);
        let first = (s.0 & MASK) as u16;
        let end = (i + (1 << SHIFT) - usize::from(first)).min(codes.len());
        let view = View {
            id: page_number(s),
            first,
            offsets: &[],
            codes: &codes[i..end],
        };
        i = end;
        Some(view)
    })
}

pub(super) fn lookup(pages: &[Page], subject: TermId) -> &[u32] {
    let Ok(i) = pages.binary_search_by_key(&page_number(subject), |p| p.id) else {
        return &[];
    };
    let mut view = pages[i].view();
    let offset = (subject.0 & MASK) as u16;
    view.before(offset);
    view.take_subject(offset)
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

    /// Split a prefix without looking at any unmodified dense slots. Sparse
    /// cuts are on subject boundaries, even for runs spanning many batches.
    fn before(&mut self, offset: u16) -> Self {
        let mut head = *self;
        let n = if self.offsets.is_empty() {
            let n = usize::from(offset.saturating_sub(self.first)).min(self.codes.len());
            self.first += n as u16;
            n
        } else {
            let n = self.offsets.partition_point(|&o| o < offset);
            (head.offsets, self.offsets) = self.offsets.split_at(n);
            n
        };
        (head.codes, self.codes) = self.codes.split_at(n);
        head
    }

    fn take_subject(&mut self, offset: u16) -> &'a [u32] {
        let codes = self.before(offset + 1).codes;
        if codes.first() == Some(&0) {
            &[]
        } else {
            codes
        }
    }
}

/// Merge page IDs lazily. A new subject can be outside the old ID interval
/// (including in a different dictionary tag), so never enumerate the gap.
fn overlay<'a>(
    old: impl Iterator<Item = View<'a>>,
    mut updates: Updates<'a>,
) -> impl Iterator<Item = Side<'a>> {
    let mut old = old.peekable();
    std::iter::from_fn(move || {
        if let Some(s) = updates.first() {
            let id = page_number(s);
            if old.peek().is_none_or(|p| p.id >= id) {
                let base = old.next_if(|v| v.id == id).unwrap_or(View {
                    id,
                    first: 0,
                    offsets: &[],
                    codes: &[],
                });
                return Some(Side {
                    base,
                    updates: updates.through(TermId(s.0 | MASK)),
                });
            }
        }
        old.next().map(|base| Side {
            base,
            updates: Updates::default(),
        })
    })
}

#[derive(Clone, Copy)]
struct Side<'a> {
    base: View<'a>,
    updates: Updates<'a>,
}

impl<'a> Side<'a> {
    fn take(&mut self, subject: TermId, offset: u16) -> &'a [u32] {
        let old = self.base.take_subject(offset);
        self.updates.take(subject).unwrap_or(old)
    }
}

/// Two subject pages whose intersection can be folded independently.
pub struct ColumnJoin<'a>(Side<'a>, Side<'a>);

pub(super) fn intersect<'a>(
    a: impl Iterator<Item = View<'a>>,
    a_updates: Updates<'a>,
    b: impl Iterator<Item = View<'a>>,
    b_updates: Updates<'a>,
) -> Vec<ColumnJoin<'a>> {
    let mut it = overlay(b, b_updates).peekable();
    let mut out = Vec::new();
    for left in overlay(a, a_updates) {
        while it.peek().is_some_and(|r| r.base.id < left.base.id) {
            it.next();
        }
        if let Some(right) = it.next_if(|r| r.base.id == left.base.id) {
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
        while let Some(s) = a.updates.first().into_iter().chain(b.updates.first()).min() {
            let offset = (s.0 & MASK) as u16;
            fold_base(
                a.base.before(offset),
                b.base.before(offset),
                lanes,
                add,
                merge,
            );
            fold_run(a.take(s, offset), b.take(s, offset), lanes, add, merge);
        }
        fold_base(a.base, b.base, lanes, add, merge);
    }
}

fn fold_run<T: Copy + Default>(
    keys: &[u32],
    values: &[u32],
    lanes: &mut [T],
    add: &impl Fn(&mut T, usize),
    merge: &impl Fn(&mut T, T),
) {
    if keys.is_empty() || values.is_empty() {
        return;
    }
    if let ([key], [value]) = (keys, values) {
        add(&mut lanes[*key as usize], *value as usize);
        return;
    }
    let mut sum = T::default();
    for &v in values {
        add(&mut sum, v as usize);
    }
    for &k in keys {
        merge(&mut lanes[k as usize], sum);
    }
}

fn fold_base<T: Copy + Default>(
    mut a: View<'_>,
    mut b: View<'_>,
    lanes: &mut [T],
    add: &impl Fn(&mut T, usize),
    merge: &impl Fn(&mut T, T),
) {
    if a.codes.is_empty() || b.codes.is_empty() {
        return;
    }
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
            fold_run(keys, values, lanes, add, merge);
        }
        if x <= y {
            left = a.next();
        }
        if y <= x {
            right = b.next();
        }
    }
}
