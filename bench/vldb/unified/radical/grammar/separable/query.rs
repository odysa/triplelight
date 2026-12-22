//! The order of unfixed roles determines whether packet streams
//! already agree globally. All unary tails agree with SPO.
use super::{
    tree::Node,
    wire::{Directory, Page},
    Relation,
};
use crate::contract::{Order, Triple, Work};
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::ops::Range;

pub(super) type Tail = (Order, [u64; 2]);

#[derive(Clone, Copy)]
pub(super) struct Box3 {
    lo: Triple,
    hi: Triple,
}
impl Box3 {
    pub fn bounds(order: Order, head: &[u64], lo: u64, hi: Option<u64>) -> Option<Self> {
        let mut out = Self {
            lo: [0; 3],
            hi: [u64::MAX; 3],
        };
        for (&axis, &value) in order.iter().zip(head) {
            out.lo[axis] = value;
            out.hi[axis] = value;
        }
        if let Some(&axis) = order.get(head.len()) {
            if hi.is_some_and(|stop| stop <= lo) {
                return None;
            }
            out.lo[axis] = lo;
            if let Some(stop) = hi {
                out.hi[axis] = stop - 1;
            }
        }
        Some(out)
    }
    fn canonical(self, order: Order) -> bool {
        let axes = order.into_iter().filter(|&a| self.lo[a] != self.hi[a]);
        axes.is_sorted()
    }
}

struct Piece<'a> {
    page: Page<'a>,
    number: usize,
    block: Node,
    ranks: Range<usize>,
}
struct Pieces<'a> {
    index: Directory<'a>,
    bounds: Box3,
    order: Order,
    pages: Range<usize>,
    active: Option<Page<'a>>,
    cursor: usize,
}

impl<'a> Pieces<'a> {
    fn new(index: Directory<'a>, order: Order, bounds: Box3, w: &mut Work) -> Self {
        Self {
            index,
            bounds,
            order,
            pages: index.subject_pages(bounds.lo[0], bounds.hi[0], w),
            active: None,
            cursor: 0,
        }
    }
    fn next(&mut self, w: &mut Work) -> Option<Piece<'a>> {
        loop {
            if let Some(page) = self.active {
                while self.cursor < page.len() {
                    let block = page.block(self.cursor);
                    self.cursor += block.len();
                    let hit =
                        page.tree()
                            .restrict(block, self.order, self.bounds.lo, self.bounds.hi, w);
                    if hit.count != 0 {
                        return Some(Piece {
                            page,
                            number: self.pages.start - 1,
                            block,
                            ranks: hit.first..hit.first + hit.count,
                        });
                    }
                }
            }
            let page = self.index.page(self.pages.next()?, w);
            self.active = page
                .tree()
                .may_match(self.bounds.lo, self.bounds.hi)
                .then_some(page);
            self.cursor = 0;
        }
    }
}

struct Values<'a> {
    run: Option<Piece<'a>>,
    pieces: Pieces<'a>,
}
impl<'a> Values<'a> {
    fn new(index: Directory<'a>, (order, head): Tail, w: &mut Work) -> Self {
        let bounds = Box3::bounds(order, &head, 0, None).unwrap();
        Self {
            run: None,
            pieces: Pieces::new(index, order, bounds, w),
        }
    }
    fn next(&mut self, w: &mut Work) -> Option<u64> {
        loop {
            if let Some(piece) = self.run.as_mut() {
                if let Some(k) = piece.ranks.next() {
                    return Some(piece.page.tree().tail(piece.block, self.pieces.order, k, w));
                }
            }
            self.run = Some(self.pieces.next(w)?);
        }
    }
}

#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Cursor<const D: usize> {
    key: [u64; D],
    page: usize,
    start: u8,
    position: u8,
    end: u8,
    tail: u8,
}
impl<const D: usize> Cursor<D> {
    fn new(
        page: Page<'_>,
        number: usize,
        block: Node,
        order: Order,
        ranks: Range<usize>,
        w: &mut Work,
    ) -> Self {
        let (key, tail) = page.tree().offer::<D>(block, order, ranks.start, w);
        w.buffered += 1;
        w.sorted += 1;
        Self {
            key,
            page: number,
            start: block.start() as u8,
            position: ranks.start as u8,
            end: ranks.end as u8,
            tail,
        }
    }
}

/// Keep a borrowed page header once per active page and one priority
/// record per matching packet. Canonical page and packet ordinal
/// break all ties after the first D fields when the rest are ordered.
fn merge<const D: usize>(
    mut pieces: Pieces<'_>,
    w: &mut Work,
    send: &mut dyn FnMut(Triple) -> bool,
) {
    let order = pieces.order;
    let mut headers = Vec::new();
    let mut last = None;
    let mut queue = BinaryHeap::new();
    while let Some(piece) = pieces.next(w) {
        if last != Some(piece.number) {
            headers.push(piece.page);
            w.buffered += 1;
            last = Some(piece.number);
        }
        queue.push(Reverse(Cursor::<D>::new(
            piece.page,
            headers.len() - 1,
            piece.block,
            order,
            piece.ranks,
            w,
        )));
    }
    while let Some(Reverse(head)) = queue.pop() {
        let page = headers[head.page];
        let block = page.block(head.start as usize);
        let row = page
            .tree()
            .finish(block, order, head.position as usize, head.key, head.tail, w);
        if !send(row) {
            return;
        }
        let next = head.position + 1;
        if next < head.end {
            let range = next as usize..head.end as usize;
            queue.push(Reverse(Cursor::<D>::new(
                page, head.page, block, order, range, w,
            )));
        }
    }
}

impl Relation {
    /// Truncate heap keys exactly where the remaining priorities are
    /// already in canonical order. This only influences pending rows.
    pub fn stable_heads(mut self) -> Self {
        self.stable = true;
        self
    }

    pub fn cursor_sizes() -> [usize; 4] {
        [
            std::mem::size_of::<Cursor<3>>(),
            std::mem::size_of::<Cursor<2>>(),
            std::mem::size_of::<Cursor<1>>(),
            std::mem::size_of::<Page<'_>>(),
        ]
    }

    pub(super) fn emit(
        &self,
        order: Order,
        query: Box3,
        w: &mut Work,
        send: &mut dyn FnMut(Triple) -> bool,
    ) {
        let mut pieces = Pieces::new(self.directory(), order, query, w);
        if !query.canonical(order) {
            if !self.stable {
                return merge::<3>(pieces, w, send);
            }
            if order[1] < order[2] {
                return merge::<1>(pieces, w, send);
            }
            return merge::<2>(pieces, w, send);
        }
        while let Some(piece) = pieces.next(w) {
            for i in piece.ranks {
                if !send(piece.page.tree().row(piece.block, order, i, w)) {
                    return;
                }
            }
        }
    }
    /// Bounds in SPO roles, both inclusive, independent of output order.
    pub fn count_box(&self, lo: Triple, hi: Triple, w: &mut Work) -> u64 {
        if (0..3).any(|d| lo[d] > hi[d]) {
            return 0;
        }
        if lo == [0; 3] && hi == [u64::MAX; 3] {
            w.read_bytes += 8;
            return self.rows as u64;
        }
        let mut cuts = Pieces::new(self.directory(), [0, 1, 2], Box3 { lo, hi }, w);
        let mut count = 0;
        while let Some(part) = cuts.next(w) {
            count += part.ranks.len() as u64;
        }
        count
    }
    pub(super) fn cardinality(&self, box3: Box3, w: &mut Work) -> u64 {
        self.count_box(box3.lo, box3.hi, w)
    }

    pub(super) fn common(
        &self,
        a: Tail,
        b: Tail,
        w: &mut Work,
        mut send: Option<&mut dyn FnMut(u64) -> bool>,
    ) -> u64 {
        let mut left = Values::new(self.directory(), a, w);
        let Some(mut x) = left.next(w) else {
            return 0;
        };
        let mut right = Values::new(self.directory(), b, w);
        let Some(mut y) = right.next(w) else {
            return 0;
        };
        let mut count = 0;
        loop {
            let (take_x, take_y) = (x <= y, y <= x);
            if x == y {
                count += 1;
                if send.as_mut().is_some_and(|f| !f(x)) {
                    break;
                }
            }
            if take_x {
                let Some(next) = left.next(w) else {
                    break;
                };
                x = next;
            }
            if take_y {
                let Some(next) = right.next(w) else {
                    break;
                };
                y = next;
            }
        }
        count
    }
}
