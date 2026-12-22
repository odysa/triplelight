//! Projection carries an interval of currently active PS rows. A child
//! sees at most one occurrence per parent row, never an edge multiplicity.
//! At the cut, retain that coordinate or expand it to low-digit packets.
use super::{Level, Projection, Span, Work};

type Sink<'a> = dyn FnMut(usize, &mut Work) -> bool + 'a;
type Occurrences<'a> = dyn FnMut(usize, Span, &mut Work) -> bool + 'a;

#[derive(Clone, Copy)]
struct Node<'a> {
    rest: &'a [Level],
    base: usize,
    capacity: usize,
}

impl<'a> Node<'a> {
    fn children(self) -> [Self; 2] {
        let capacity = self.capacity / 2;
        [self.base, self.base + capacity].map(|base| Self {
            rest: &self.rest[1..],
            base,
            capacity,
        })
    }

    fn range(self, band: &Span) -> Span {
        let lo = band.start.saturating_sub(self.base);
        let hi = band.end.saturating_sub(self.base).min(self.capacity);
        lo..hi
    }
}

struct Match<'a, 'b> {
    emit: Option<&'a mut Sink<'b>>,
    count: u64,
}

impl Projection<'_> {
    fn root(&self) -> Node<'_> {
        Node {
            rest: &self.tree.levels,
            base: 0,
            capacity: self.unit() << self.tree.levels.len(),
        }
    }

    pub(in super::super) fn boundary(&self, mut i: usize, code: usize, w: &mut Work) -> usize {
        let depth = self.tree.levels.len();
        let bucket = if self.tree.composed() {
            code / self.unit()
        } else {
            code >> self.tree.suffix
        };
        for (step, level) in self.tree.levels.iter().enumerate() {
            let bit = (bucket >> (depth - 1 - step)) & 1;
            i = level.cut(i, bit != 0, w);
        }
        if let Some(clip) = self.clip() {
            clip.boundary(self.axis().cut(i, w), code % clip.capacity(), w)
        } else if self.tree.suffix == 0 {
            i
        } else {
            self.suffix.boundary(self.axis().cut(i, w), code, w)
        }
    }

    pub(in super::super) fn map(&self, rows: Span, code: usize, w: &mut Work) -> Span {
        self.boundary(rows.start, code, w)..self.boundary(rows.end, code, w)
    }

    pub(in super::super) fn owner(&self, terminal: usize, w: &mut Work) -> usize {
        let mut i = if let Some(clip) = self.clip() {
            clip.owner(terminal, w)
        } else if self.tree.suffix == 0 {
            terminal
        } else {
            self.packets.owner(self.suffix.back(terminal, w).1, w)
        };
        for level in self.tree.levels.iter().rev() {
            i = level.parent(i, w);
        }
        i
    }

    pub(in super::super) fn weight(&self, rows: Span, w: &mut Work) -> usize {
        if rows.len() == self.tree.rows {
            self.tree.edges
        } else {
            self.mass(self.root(), rows, w)
        }
    }

    pub(super) fn subtree_mass(&self, depth: usize, rows: Span, w: &mut Work) -> usize {
        let rest = &self.tree.levels[depth..];
        let node = Node {
            rest,
            base: 0,
            capacity: self.unit() << rest.len(),
        };
        self.mass(node, rows, w)
    }

    fn mass(&self, node: Node, rows: Span, w: &mut Work) -> usize {
        if rows.is_empty() {
            return 0;
        }
        let Some(level) = node.rest.first() else {
            return if node.capacity == 1 {
                rows.len()
            } else {
                self.axis().expand(rows, w).len()
            };
        };
        let [a, b] = node.children();
        self.mass(a, level.child(&rows, false, w), w) + self.mass(b, level.child(&rows, true, w), w)
    }

    pub(in super::super) fn row(&self, r: Span, band: Span, w: &mut Work, emit: &mut Sink) -> bool {
        if band.is_empty() {
            return true;
        }
        Self::visit(self.root(), r, &band, w, &mut |node, active, w| {
            if node.capacity == 1 {
                return emit(node.base, w);
            }
            let items = self.axis().expand(active, w);
            let range = node.range(&band);
            if let Some(clip) = self.clip() {
                return clip.row(items, range, w, &mut |value, w| emit(node.base + value, w));
            }
            let lo = items.start + self.suffix.less(items.clone(), range.start, w);
            let hi = items.start + self.suffix.less(items, range.end, w);
            (lo..hi).all(|i| emit(node.base + self.suffix.route(i, w).0, w))
        })
    }

    pub(in super::super) fn leaves(
        &self,
        rows: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut Occurrences,
    ) -> bool {
        Self::visit(self.root(), rows, band, w, &mut |node, active, w| {
            if node.capacity == 1 {
                return emit(node.base, active, w);
            }
            let items = self.axis().expand(active, w);
            if let Some(clip) = self.clip() {
                return clip.leaves(items, &node.range(band), w, &mut |value, span, w| {
                    emit(node.base + value, span, w)
                });
            }
            self.suffix
                .leaves(items, &node.range(band), w, &mut |value, span, w| {
                    emit(node.base + value, span, w)
                })
        })
    }

    fn visit(
        node: Node,
        rows: Span,
        band: &Span,
        w: &mut Work,
        emit: &mut dyn FnMut(Node, Span, &mut Work) -> bool,
    ) -> bool {
        if rows.is_empty() || node.range(band).is_empty() {
            return true;
        }
        let Some(level) = node.rest.first() else {
            return emit(node, rows, w);
        };
        let [a, b] = node.children();
        Self::visit(a, level.child(&rows, false, w), band, w, emit)
            && Self::visit(b, level.child(&rows, true, w), band, w, emit)
    }

    pub(in super::super) fn intersect(
        &self,
        a: Span,
        b: Span,
        w: &mut Work,
        emit: Option<&mut Sink>,
    ) -> u64 {
        if a == b && emit.is_none() {
            return self.weight(a, w) as u64;
        }
        let mut matches = Match { emit, count: 0 };
        self.meet(self.root(), a, b, w, &mut matches);
        matches.count
    }

    fn meet(&self, node: Node, a: Span, b: Span, w: &mut Work, state: &mut Match) -> bool {
        if a.is_empty() || b.is_empty() {
            return true;
        }
        if let Some(level) = node.rest.first() {
            for (side, child) in node.children().into_iter().enumerate() {
                let left = level.child(&a, side != 0, w);
                if !left.is_empty()
                    && !self.meet(child, left, level.child(&b, side != 0, w), w, state)
                {
                    return false;
                }
            }
            return true;
        }
        if node.capacity == 1 {
            state.count += 1;
            return state.emit.as_mut().is_none_or(|f| f(node.base, w));
        }
        let x = self.axis().expand(a, w);
        let y = self.axis().expand(b, w);
        let mut more = true;
        let has_sink = state.emit.is_some();
        let mut notify = |o, w: &mut Work| {
            more = state.emit.as_mut().is_none_or(|f| f(node.base + o, w));
            more
        };
        if let Some(clip) = self.clip() {
            state.count += clip.intersect(x, y, w, if has_sink { Some(&mut notify) } else { None });
        } else {
            state.count +=
                self.suffix
                    .intersect(x, y, w, if has_sink { Some(&mut notify) } else { None });
        }
        more
    }
}
