//! A small, independent exhaustive oracle. Branch on the first
//! physical chain, not on a matching or the builder's tie breakers.
use super::cover::Cell;

struct Search<'a> {
    cells: &'a [Cell],
    paths: Vec<Vec<Cell>>,
    report: &'a mut dyn FnMut(&[Vec<Cell>]),
    count: usize,
}

impl Search<'_> {
    fn next(&mut self, remaining: u32) {
        if remaining == 0 {
            (self.report)(&self.paths);
            self.count += 1;
            return;
        }
        self.paths.push(Vec::new());
        self.extend(remaining);
        self.paths.pop();
    }
    fn extend(&mut self, remaining: u32) {
        let index = self.paths.len() - 1;
        let last = self.paths[index].last().copied();
        // Every suffix chain must project after the current chain
        // within each row and before it within each column.
        let ready = last.is_some()
            && self.cells.iter().enumerate().all(|(i, b)| {
                remaining & (1 << i) == 0
                    || self.paths[index]
                        .iter()
                        .all(|a| (a[0] != b[0] || a[1] < b[1]) && (a[1] != b[1] || a[0] > b[0]))
            });
        if ready {
            self.next(remaining);
        }
        for i in 0..self.cells.len() {
            let q = 1 << i;
            if remaining & q == 0 {
                continue;
            }
            let p = self.cells[i];
            if let Some(a) = last {
                if !(a[0]..=a[0] + 1).contains(&p[0]) || !(a[1]..=a[1] + 1).contains(&p[1]) {
                    continue;
                }
            }
            self.paths[index].push(p);
            self.extend(remaining ^ q);
            self.paths[index].pop();
        }
    }
}

pub(super) fn orders(cells: &[Cell], report: &mut dyn FnMut(&[Vec<Cell>])) -> usize {
    assert!(cells.len() <= 12);
    let mut e = Search {
        cells,
        paths: Vec::new(),
        report,
        count: 0,
    };
    e.next((1 << cells.len()) - 1);
    e.count
}
