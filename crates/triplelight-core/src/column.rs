//! A partial function from subjects to objects. Subject IDs are implicit. Local
//! object codes make group and filter state proportional to the active domain.
use crate::model::{TermId, TripleBatch};
use std::collections::HashMap;
use std::io;

/// A lossless representation of a complete, single-valued predicate.
pub struct FunctionalColumn {
    first: TermId,
    codes: Box<[u32]>,
    objects: Box<[TermId]>,
}

impl FunctionalColumn {
    /// Validate a PSO scan while encoding it. Reject duplicates (including across
    /// batch boundaries), sparse subject domains and large object dictionaries.
    /// An incomplete scan or I/O failure must never publish a partial column.
    pub fn encode(
        batches: impl Iterator<Item = io::Result<TripleBatch>>,
        rows: usize,
        limit: usize,
    ) -> io::Result<Option<Self>> {
        let max_span = rows.saturating_add(rows / 4).min(limit / 4);
        if rows == 0 || rows > max_span {
            return Ok(None);
        }
        let mut first = None;
        let mut codes = Vec::with_capacity(max_span);
        let mut objects = vec![TermId(0)];
        // Most predicates reference a small contiguous region of the global
        // dictionary. Keep its low bits in a direct table, checking the full
        // ID on every hit. Only colliding IDs need a hash table.
        let mut direct = vec![0u32; rows.min(1 << 17).next_power_of_two()];
        let mask = direct.len() - 1;
        let mut collisions = HashMap::new();
        let mut seen = 0;
        for batch in batches {
            let batch = batch?;
            for (&s, &o) in batch.cols[1].iter().zip(&batch.cols[2]) {
                let base = first.get_or_insert(s);
                let Some(i) =
                    s.0.checked_sub(base.0)
                        .and_then(|d| usize::try_from(d).ok())
                else {
                    return Ok(None);
                };
                if i < codes.len() || i >= max_span || o.0 == 0 {
                    return Ok(None);
                }
                let slot = &mut direct[o.0 as usize & mask];
                let code = if *slot == 0 {
                    *slot = objects.len() as u32;
                    objects.push(o);
                    *slot
                } else if objects[*slot as usize] == o {
                    *slot
                } else {
                    *collisions.entry(o).or_insert_with(|| {
                        objects.push(o);
                        (objects.len() - 1) as u32
                    })
                };
                if objects.len() > 262_145 || objects.len() * 8 > limit - (i + 1) * 4 {
                    return Ok(None);
                }
                codes.resize(i, 0);
                codes.push(code);
                seen += 1;
            }
        }
        if seen != rows {
            return Ok(None);
        }
        Ok(Some(Self {
            first: first.expect("nonempty scan"),
            codes: codes.into_boxed_slice(),
            objects: objects.into_boxed_slice(),
        }))
    }

    /// Number of accumulator lanes, including the absent-edge lane.
    pub fn lanes(&self) -> usize {
        self.objects.len()
    }

    /// Compile a request-specific lookup table. Never pass the missing ID
    /// to a dictionary resolver. A failed translation declines the fast path.
    pub fn translate<T: Default>(&self, mut f: impl FnMut(TermId) -> Option<T>) -> Option<Vec<T>> {
        let mut table = Vec::with_capacity(self.lanes());
        table.push(T::default());
        for &id in &self.objects[1..] {
            table.push(f(id)?);
        }
        Some(table)
    }

    /// Decode one accumulator per real object, omitting the missing lane.
    pub fn groups<'a, T: 'a>(&'a self, totals: Vec<T>) -> impl Iterator<Item = (TermId, T)> + 'a {
        assert_eq!(self.lanes(), totals.len());
        self.objects.iter().copied().zip(totals).skip(1)
    }

    /// Object at a subject, including the range and hole checks.
    pub fn get(&self, subject: TermId) -> Option<TermId> {
        let i = usize::try_from(subject.0.checked_sub(self.first.0)?).ok()?;
        let code = *self.codes.get(i)?;
        (code != 0).then(|| self.objects[code as usize])
    }

    /// Equijoin on subject by slicing the intersection of the two intervals.
    /// The caller must skip pairs where either code is zero.
    pub fn aligned<'a>(&'a self, other: &'a Self) -> (&'a [u32], &'a [u32]) {
        let start = self.first.max(other.first);
        let tail = |c: &'a Self| {
            usize::try_from(start.0 - c.first.0)
                .ok()
                .and_then(|i| c.codes.get(i..))
                .unwrap_or_default()
        };
        let (a, b) = (tail(self), tail(other));
        let n = a.len().min(b.len());
        (&a[..n], &b[..n])
    }

    pub fn heap_bytes(&self) -> usize {
        self.codes.len() * 4 + self.objects.len() * 8
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn batch(rows: &[(u64, u64)]) -> io::Result<TripleBatch> {
        Ok(TripleBatch {
            cols: [
                vec![TermId(1); rows.len()],
                rows.iter().map(|r| TermId(r.0)).collect(),
                rows.iter().map(|r| TermId(r.1)).collect(),
            ],
        })
    }

    #[test]
    fn alignment_preserves_holes_offsets_and_local_dictionaries() {
        let column = |rows: &[_]| {
            FunctionalColumn::encode([batch(rows)].into_iter(), rows.len(), 128)
                .unwrap()
                .unwrap()
        };
        let a = column(&[(7, 50), (8, 60), (10, 50), (11, 60)]);
        let b = column(&[(8, 60), (9, 50), (10, 60), (11, 50), (12, 50)]);
        assert_eq!(a.aligned(&b), (&[2, 0, 1, 2][..], &[1, 2, 1, 2][..]));
        assert_eq!(a.get(TermId(9)), None);
        assert_eq!(a.get(TermId(10)), Some(TermId(50)));
        assert_eq!(a.get(TermId(6)), None);
        assert_eq!(a.get(TermId(u64::MAX)), None);
        assert_eq!(a.aligned(&column(&[(u64::MAX, 5)])), (&[][..], &[][..]));
    }

    #[test]
    fn repeated_low_bit_collisions_keep_distinct_codes() {
        let rows = [(1, 1), (2, 5), (3, 9), (4, 5)];
        let col = FunctionalColumn::encode([batch(&rows)].into_iter(), 4, 128)
            .unwrap()
            .unwrap();
        assert_eq!(col.lanes(), 4);
        for (s, o) in rows {
            assert_eq!(col.get(TermId(s)), Some(TermId(o)));
        }
    }

    #[test]
    fn never_publish_partial_multivalued_sparse_or_over_budget_columns() {
        for second in [batch(&[(1, 3)]), batch(&[(9, 4)]), batch(&[])] {
            assert!(
                FunctionalColumn::encode([batch(&[(1, 2)]), second].into_iter(), 2, 128)
                    .unwrap()
                    .is_none()
            );
        }
        assert!(
            FunctionalColumn::encode([batch(&[(1, 2)])].into_iter(), 1, 8)
                .unwrap()
                .is_none()
        );
        let failed = [batch(&[(1, 2)]), Err(io::Error::other("read failed"))];
        assert!(FunctionalColumn::encode(failed.into_iter(), 2, 128).is_err());
    }
}
