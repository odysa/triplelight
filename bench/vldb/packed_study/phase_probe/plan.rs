//! Two boundaries, six counts, and one longest-feasible phase scan.
use super::{DiskIndex, common, invalid, part, width};
use std::{
    io::{self, IoSliceMut},
    ops::Range,
};

fn after(index: &DiskIndex, first: usize, stop: usize, cap: usize) -> usize {
    let mut end = first + 1;
    while end < stop && width(index, first..end + 1) <= cap {
        end += 1;
    }
    end
}

fn counts(index: &DiskIndex, mut first: usize, stop: usize, cap: usize) -> usize {
    let mut n = 0;
    while first < stop {
        first = after(index, first, stop, cap);
        n += 1;
    }
    n
}

#[derive(Clone)]
pub(super) struct Reader<'a> {
    index: &'a DiskIndex,
    demand: Range<usize>,
    held: Range<usize>,
    cuts: [usize; 3],
    cap: usize,
}

pub(super) struct Group {
    pub frames: Range<usize>,
    pub source: Range<usize>,
    pub target: Range<usize>,
    pub temporary: usize,
    table: usize,
}

#[derive(Debug)]
pub(super) struct Extent {
    pub stop: usize,
    pub temporary: usize,
    pub table: usize,
}

impl<'a> Reader<'a> {
    pub(super) fn new(
        index: &'a DiskIndex,
        cap: usize,
        demand: Range<usize>,
        held: Range<usize>,
        align: bool,
    ) -> Self {
        let i = demand.start;
        let j = demand.end;
        let a = held.start;
        let b = held.end;
        let mut cuts = [j; 3];
        if align {
            let n = |start, stop| counts(index, start, stop, cap);
            let (left, right, all) = (n(i, a), n(b, j), n(i, j));
            if left + n(a, b) + right == all {
                cuts = [a, b, j];
            } else if left + n(a, j) == all {
                cuts[0] = a;
            } else if n(i, b) + right == all {
                cuts[0] = b;
            }
        }
        Self {
            index,
            demand,
            held,
            cuts,
            cap,
        }
    }

    pub(super) fn start(&self) -> usize {
        self.demand.start
    }

    pub(super) fn phase(&self, scratch: usize) -> io::Result<Option<Extent>> {
        let mut result = Extent {
            stop: self.start(),
            temporary: 0,
            table: 0,
        };
        for group in self.clone() {
            let n = result.temporary.max(group.temporary);
            let table = result.table.max(group.table);
            if group.temporary + group.table > scratch {
                return Err(invalid());
            }
            if n + table > scratch {
                break;
            }
            result = Extent {
                stop: group.frames.end,
                temporary: n,
                table,
            };
        }
        Ok((result.stop > self.start()).then_some(result))
    }
}

impl Iterator for Reader<'_> {
    type Item = Group;

    fn next(&mut self) -> Option<Self::Item> {
        let start = self.start();
        let stop = self.cuts.into_iter().find(|&cut| cut > start)?;
        let end = after(self.index, start, stop, self.cap);
        let frames = start..end;
        let bytes = width(self.index, frames.clone());
        let intersection = common(&frames, &self.held);
        let source = part(self.index, start, intersection.clone());
        let target = part(self.index, self.held.start, intersection);
        let temporary = bytes - source.len();
        let table = if temporary == 0 || source.is_empty() {
            0
        } else {
            let middle = source.start != 0 && source.end != bytes;
            (2 + usize::from(middle)) * size_of::<IoSliceMut<'_>>()
        };
        self.demand.start = end;
        Some(Group {
            frames,
            source,
            target,
            temporary,
            table,
        })
    }
}
