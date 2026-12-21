//! Adaptive order observes completed clock charges only. The two
//! unretired prefixes share their earliest unfinished-axis corner.
use super::{Failure, Replay, Sweep, Work};

#[derive(Default)]
struct Front {
    i: usize,
    j: usize,
    // Exclusive ends of the currently active row and column.
    right: usize,
    down: usize,
    live: [usize; 2],
    kept: [usize; 2],
}

impl Front {
    fn choose(&self, external: bool, record: &Replay) -> (usize, usize) {
        let (i, j) = (self.i, self.j);
        if self.right == j {
            debug_assert_eq!(self.down, i);
            return (i, j);
        }
        // Only the served cells in the replay ledger are visible.
        let n = record.product.stats.classes[1];
        let a = record.cells[i * n + self.right - 1].cost[0];
        let b = record.cells[(self.down - 1) * n + j].cost[1];
        let mut r = (self.live[1] - b) + self.kept[0];
        let mut c = (self.live[0] - a) + self.kept[1];
        if !external {
            // This cell was already served, possibly before promotion.
            let [p, q] = record.cells[i * n + j].cost;
            r += a - p;
            c += b - q;
        }
        if r <= c {
            (i, self.right)
        } else {
            (self.down, j)
        }
    }

    fn finish(&mut self, record: &Replay, x: usize, y: usize) {
        let [m, n] = record.product.stats.classes;
        let t = x * n + y;
        let event = record.cells[t];
        let previous = [
            if y == 0 {
                0
            } else {
                record.cells[t - 1].cost[0]
            },
            if x == 0 {
                0
            } else {
                record.cells[t - n].cost[1]
            },
        ];
        let released = [y + 1 == n, x + 1 == m];
        for axis in 0..2 {
            self.live[axis] += event.cost[axis] - previous[axis];
            if released[axis] {
                self.live[axis] -= event.cost[axis];
                self.kept[axis] += event.cost[axis] - event.released[axis];
            }
        }
        debug_assert_eq!(
            record.current,
            record.fixed + self.live.iter().chain(&self.kept).sum::<usize>()
        );
        if x == self.i {
            debug_assert_eq!(self.right, y);
            self.right += 1;
        }
        if y == self.j {
            debug_assert_eq!(self.down, x);
            self.down += 1;
        }
        if released[0] {
            debug_assert_eq!(x, self.i);
            self.i += 1;
            self.right = self.j + usize::from(self.down > self.i);
        }
        if released[1] {
            debug_assert_eq!(y, self.j);
            self.j += 1;
            self.down = self.i + usize::from(self.right > self.j);
        }
    }
}

impl Sweep<'_> {
    pub(super) fn online(&mut self, external: bool, w: &mut Work) -> Result<(), Failure> {
        let mut front = Front::default();
        for _ in 0..self.record.cells.len() {
            let (i, j) = front.choose(external, &self.record);
            self.visit(i, j, w)?;
            front.finish(&self.record, i, j);
        }
        debug_assert_eq!([front.i, front.j], self.record.product.stats.classes);
        Ok(())
    }
}
