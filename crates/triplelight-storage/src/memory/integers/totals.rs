//! Preserve precision locally. Prefixes at unrelated scales never need
//! a common denominator until a filter actually selects both scales.
use super::*;
use std::collections::BTreeMap;

#[derive(Default)]
pub(super) struct Index(Box<[Column]>);
struct Column {
    predicate: TermId,
    lanes: Box<[Lane]>,
}
struct Lane {
    scale: u32,
    cells: Box<[Cell]>,
}
struct Cell {
    key: i64,
    sum: i128,
    count: usize,
}

impl IntegerSnapshot {
    /// Build optional decimal SUM/AVG summaries over complete predicates.
    /// The byte limit includes retained columns, lanes and cells. Temporary
    /// construction maps, slice handles on the snapshot and allocator
    /// overhead are outside this retained-size limit.
    pub fn with_decimal_totals(mut self, mut bytes: usize) -> Result<Self, StorageError> {
        self.3 = Index::default();
        let mut columns = Vec::new();
        for (p, rows) in self.0.index(Perm::Pos).groups() {
            if bytes < size_of::<Column>() + size_of::<Lane>() + size_of::<Cell>() {
                break;
            }
            if let Some(column) = Column::build(&self.0, p, rows, bytes)? {
                bytes -= column.bytes();
                columns.push(column);
            }
        }
        self.3 = Index(columns.into_boxed_slice());
        Ok(self)
    }
    /// Charged bytes of the retained decimal summaries.
    pub fn decimal_totals_bytes(&self) -> usize {
        self.3.0.iter().map(Column::bytes).sum()
    }
}

impl Column {
    fn bytes(&self) -> usize {
        size_of::<Self>()
            + size_of_val(&*self.lanes)
            + self
                .lanes
                .iter()
                .map(|l| size_of_val(&*l.cells))
                .sum::<usize>()
    }

    fn build(
        snap: &MemorySnapshot,
        predicate: TermId,
        rows: &[[TermId; 2]],
        budget: usize,
    ) -> Result<Option<Self>, StorageError> {
        let mut groups = BTreeMap::new();
        let mut charge = size_of::<Self>();
        for run in rows.chunk_by(|a, b| a[0] == b[0]) {
            let id = run[0][0];
            let parts = if id_tag::of(id) == id_tag::SIGNED_DECIMAL {
                signed::parts(id).map(|(m, s)| (i128::from(m), s))
            } else if id_tag::of(id) == id_tag::INLINE_INT {
                return Ok(None);
            } else {
                let mut parts = None;
                let mut blank = false;
                snap.with_term(id, &mut |term| match term {
                    TermRef::BlankNode(_) => blank = true,
                    TermRef::Literal(l) if l.datatype() == xsd::DECIMAL => {
                        parts = exact_decimal(l.value())
                    }
                    _ => {}
                })?;
                if blank {
                    continue;
                }
                parts
            };
            let Some((mut m, mut scale)) = parts else {
                return Ok(None);
            };
            while scale > 0 && m % 10 == 0 {
                m /= 10;
                scale -= 1;
            }
            let key = decimal_key(m, scale);
            let lane = groups.entry((scale, m < 0)).or_insert_with(|| {
                charge += size_of::<Lane>();
                BTreeMap::new()
            });
            let cell = lane.entry(key).or_insert_with(|| {
                charge += size_of::<Cell>();
                Cell {
                    key,
                    sum: 0,
                    count: 0,
                }
            });
            if charge > budget {
                return Ok(None);
            }
            let Some(sum) = m
                .checked_mul(run.len() as i128)
                .and_then(|x| x.checked_add(cell.sum))
            else {
                return Ok(None);
            };
            cell.sum = sum;
            cell.count += run.len();
        }
        if groups.is_empty() {
            return Ok(None);
        }
        let mut lanes = Vec::with_capacity(groups.len());
        for ((scale, _), cells) in groups {
            let mut prefix = Vec::with_capacity(cells.len());
            let (mut sum, mut count) = (0i128, 0usize);
            for mut cell in cells.into_values() {
                let Some(next) = sum.checked_add(cell.sum) else {
                    return Ok(None);
                };
                sum = next;
                count += cell.count;
                cell.sum = sum;
                cell.count = count;
                prefix.push(cell);
            }
            lanes.push(Lane {
                scale,
                cells: prefix.into_boxed_slice(),
            });
        }
        let column = Self {
            predicate,
            lanes: lanes.into_boxed_slice(),
        };
        debug_assert_eq!(charge, column.bytes());
        Ok(Some(column))
    }
}

impl Index {
    pub(super) fn visit(
        &self,
        p: TermId,
        cuts: std::ops::Range<(i64, bool)>,
        emit: &mut dyn FnMut(i128, u32, usize),
    ) -> Option<()> {
        let i = self.0.binary_search_by_key(&p, |c| c.predicate).ok()?;
        let (lo, hi) = (boundary(cuts.start)?, boundary(cuts.end)?);
        if lo >= hi {
            return Some(());
        }
        for lane in &self.0[i].lanes {
            let prefix = |x| {
                let end = lane.cells.partition_point(|c| c.key < x);
                lane.cells[..end]
                    .last()
                    .map_or((0, 0), |c| (c.sum, c.count))
            };
            let (a, n) = prefix(lo);
            let (b, m) = prefix(hi);
            if m > n {
                emit(b - a, lane.scale, m - n);
            }
        }
        Some(())
    }
}
