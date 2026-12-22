//! Compile a single object into the predicates traversed on its way
//! from a row to an edge. Membership in the opposite child is irrelevant.
//! A shared parent contributes exactly one position on the selected path.
use super::super::super::bits::RowPath;
use super::{Bands, Level, Matrix, Span, Work};

impl Bands {
    pub(in super::super::super) fn flag_path<'a>(
        &'a self,
        mut rows: Span,
        code: usize,
        path: &mut RowPath<'a>,
        w: &mut Work,
    ) -> Option<(Span, &'a Matrix, usize)> {
        if let Some(matrix) = self.flat() {
            return Some((rows, matrix, code));
        }
        if let Some(clip) = self.clip() {
            return Some((rows, &self.labels, clip.flag_label(code, path)));
        }
        let projection = self.branch()?;
        let levels = &projection.tree.levels;
        let unit = projection.unit();
        let bucket = code / unit;
        for (i, level) in levels.iter().enumerate() {
            let right = (bucket >> (levels.len() - 1 - i)) & 1 != 0;
            let next = level.child(&rows, right, w);
            if next.is_empty() {
                return None;
            }
            if rows.len() != next.len() {
                match level {
                    Level::Both(_) => unreachable!(),
                    Level::Choice(bits) => path.push(bits, &rows, right, w),
                    Level::Branch(l, r) => path.push(if right { r } else { l }, &rows, true, w),
                    Level::Ternary(t) => t.gate(&rows, right, path, w),
                }
            }
            rows = next;
        }
        let label = code % unit;
        let label = projection
            .clip()
            .map_or(label, |clip| clip.flag_label(label, path));
        Some((rows, projection.suffix, label))
    }
}
