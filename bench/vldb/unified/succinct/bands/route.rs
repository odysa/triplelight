//! Retain a matching digit's terminal slot as the address of its child
//! row. The lower rank yields the next candidate if that child fails.
use super::super::bits::Span;
use super::Bands;
use crate::contract::Work;

#[derive(Default, Clone, Copy)]
pub(super) struct Navigation {
    near: bool,
    pub(super) route: bool,
}

impl Bands {
    pub(in super::super) fn configure(&mut self, mode: &str) {
        self.navigation = Navigation {
            near: matches!(mode, "near" | "fused"),
            route: matches!(mode, "route" | "fused"),
        };
        if let Some(child) = self.child.as_mut() {
            child.configure(mode);
        }
    }

    pub(super) fn group(&self, id: usize, w: &mut Work) -> Span {
        if self.navigation.near {
            self.starts.adjacent(id, w)
        } else {
            self.starts.group(id, w)
        }
    }

    pub(super) fn expand(&self, span: Span, w: &mut Work) -> Span {
        if self.navigation.near {
            if span.is_empty() {
                let i = self.starts.cut(span.start, w);
                return i..i;
            }
            if span.len() == 1 {
                return self.group(span.start, w);
            }
        }
        self.starts.expand(span, w)
    }

    fn complete(&self, digit: usize, terminal: usize, w: &mut Work) -> usize {
        let prefix = digit << self.shift;
        if let Some(child) = &self.child {
            let at = child.starts.cut(terminal, w);
            let (x, j) = child.labels.route(at, w);
            prefix | child.complete(x, j, w)
        } else {
            prefix
        }
    }

    pub(super) fn seek_down(&self, row: Span, code: usize, w: &mut Work) -> Option<usize> {
        let digit = code >> self.shift;
        let low = self.low(code);
        let (lower, hit) = if row.len() == 1 || digit == 0 {
            let (x, terminal) = self.labels.route(row.start, w);
            if x < digit {
                return None;
            }
            if x > digit || low == 0 {
                return Some(self.complete(x, terminal, w));
            }
            (0, Some(terminal))
        } else {
            self.labels.lower_terminal(row.clone(), digit, w)
        };
        if let Some(terminal) = hit {
            if low == 0 {
                return Some(self.complete(digit, terminal, w));
            }
            if let Some(child) = &self.child {
                let sub = child.group(terminal, w);
                if let Some(found) = child.seek_down(sub, low, w) {
                    return Some((digit << self.shift) | found);
                }
            }
        }
        // Equal digit absent, or present with every suffix too small.
        let i = row.start + lower + usize::from(hit.is_some());
        (i < row.end).then(|| {
            let (x, terminal) = self.labels.route(i, w);
            self.complete(x, terminal, w)
        })
    }
}
