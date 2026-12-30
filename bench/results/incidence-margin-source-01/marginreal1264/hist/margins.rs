//! Subject-run lengths and differences of consecutive posting ends.
//! All degrees are positive and refer to the complete predicate.
use crate::{check, seg::Frame};
use std::{collections::BTreeMap, io};

const SMALL: usize = 2048;

#[derive(Default)]
pub(crate) struct Margin {
    near: Vec<u32>,
    far: BTreeMap<u32, u32>,
    pub(crate) vertices: u32,
    pub(crate) squares: u64,
    pub(crate) max: u32,
}

impl Margin {
    fn new() -> Self {
        Self {
            near: vec![0; SMALL],
            ..Self::default()
        }
    }

    #[inline]
    fn push(&mut self, d: u32) {
        if (d as usize) < SMALL {
            self.near[d as usize] += 1;
        } else {
            *self.far.entry(d).or_default() += 1;
        }
        self.vertices += 1;
        self.squares += u64::from(d) * u64::from(d);
        self.max = self.max.max(d);
    }

    pub(crate) fn buckets(&self) -> impl Iterator<Item = (u32, u32)> + '_ {
        self.far.iter().rev().map(|(&d, &v)| (d, v)).chain(
            self.near
                .iter()
                .enumerate()
                .skip(1)
                .rev()
                .filter_map(|(i, &v)| (v != 0).then_some((i as u32, v))),
        )
    }

    pub(crate) fn singles(&self) -> u32 {
        self.near[1]
    }
}

pub(crate) fn extract(
    f: &Frame<'_>,
    mut row: impl FnMut(u32),
    mut col: impl FnMut(u32),
) -> io::Result<(Margin, Margin, usize)> {
    let mut subjects = f.subjects.cursor();
    let mut ends = f.ends.cursor();
    let heap = subjects.heap() + ends.heap();
    let mut columns = Margin::new();
    let mut last_end = 0;
    for _ in 0..f.g {
        let next = ends.value()?;
        check(last_end < next && next <= f.n, "object ends")?;
        let degree = (next - last_end) as u32;
        columns.push(degree);
        col(degree);
        last_end = next;
    }
    ends.close()?;
    check(last_end == f.n, "posting coverage")?;
    let mut rows = Margin::new();
    let mut last_key = subjects.value()?;
    let mut first = 0;
    for at in 1..f.n {
        let key = subjects.value()?;
        if key != last_key {
            check(key > last_key, "subject order")?;
            let degree = (at - first) as u32;
            rows.push(degree);
            row(degree);
            first = at;
            last_key = key;
        }
    }
    subjects.close()?;
    let degree = (f.n - first) as u32;
    rows.push(degree);
    row(degree);
    check(
        rows.max <= columns.vertices && columns.max <= rows.vertices,
        "simple relation",
    )?;
    Ok((rows, columns, heap))
}
