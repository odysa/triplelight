//! Compute the joint-degree table directly inside a PSO writer.
mod classes;
mod rows;

use crate::{Spec, bytes, ensure, fill};
use classes::{Classes, Histogram};
pub(super) use rows::Rows;
use std::io::{self, Write};

const BUDGET: usize = 2304 << 20;

// Retain the 32 MiB writer allowance and reserve another 8 MiB for
// streaming buffers, classes and their scratch arrays. With n<=300M,
// each class array holds <= 4096+n/4096 degree and mass pairs.
fn requirement(s: Spec, counters: usize) -> usize {
    let fallback = s.workspace() + bytes(s.n);
    let live = (32 << 20) + 8 * s.n + 4 * s.g + bytes(s.n) + counters;
    fallback.max(live) + (8 << 20)
}
pub(super) fn preflight(s: Spec) -> io::Result<()> {
    ensure(requirement(s, 0) <= BUDGET, "joint staging workspace")
}
pub(super) struct Census<'a> {
    stream: &'a mut dyn Write,
    stats: &'a mut dyn Write,
    frame: u32,
}
impl<'a> Census<'a> {
    pub(super) fn new(
        stream: &'a mut dyn Write,
        stats: &'a mut dyn Write,
        frames: usize,
    ) -> io::Result<Self> {
        stream.write_all(b"TLJDM001")?;
        stream.write_all(&(frames as u32).to_le_bytes())?;
        writeln!(
            stats,
            "frame\tedges\tobjects\trow_classes\tcol_classes\tcells\tpivot\tskipped\tvisits\tbitmap\tcounters\tworkspace"
        )?;
        Ok(Self {
            stream,
            stats,
            frame: 0,
        })
    }
    pub(super) fn record(
        &mut self,
        s: Spec,
        rows: Rows,
        labels: &[u32],
        degrees: &[u32],
    ) -> io::Result<()> {
        ensure(
            labels.len() == s.n && degrees.len() == s.g,
            "frame axis lengths",
        )?;
        let mut rh = Histogram::new(s.n)?;
        rows.visit(|d, span| rh.add(d, span.len() as u32));
        let r = rh.finish(s.n)?;
        let mut ch = Histogram::new(s.n)?;
        for &d in degrees {
            ch.add(d, d);
        }
        let c = ch.finish(s.n)?;
        let counters = 4 * r.len() * c.len();
        let memory = requirement(s, counters);
        ensure(memory <= BUDGET, "joint counter workspace")?;
        let mut table = fill(r.len() * c.len(), 0u32)?;
        let pivot = r.pivot();
        let (omitted, mass) = r.values()[pivot];
        let mut visits = 0usize;
        if c.len() == 1 {
            for (x, &(_, m)) in table.iter_mut().zip(r.values()) {
                *x = m;
            }
        } else {
            if r.len() > 1 {
                rows.visit(|d, span| {
                    if d == omitted {
                        return;
                    }
                    let start = r.find(d) * c.len();
                    let out = &mut table[start..start + c.len()];
                    visits += span.len();
                    for &x in &labels[span] {
                        out[c.find(degrees[x as usize])] += 1;
                    }
                });
            }
            ensure(visits + mass as usize == s.n, "coverage of non-pivot slots")?;
            // Each column has a known total. Its non-pivot cells
            // are now known. Recover the remaining one by subtraction.
            for (j, &(_, m)) in c.values().iter().enumerate() {
                let observed = table.chunks_exact(c.len()).map(|x| x[j]).sum::<u32>();
                ensure(observed <= m, "negative residual")?;
                table[pivot * c.len() + j] = m - observed;
            }
        }
        let count = self.output(s.n, &r, &c, &table)?;
        writeln!(
            self.stats,
            "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            self.frame,
            s.n,
            s.g,
            r.len(),
            c.len(),
            count,
            omitted,
            s.n - visits,
            visits,
            bytes(s.n),
            counters,
            memory
        )?;
        self.frame += 1;
        Ok(())
    }

    fn output(
        &mut self,
        n: usize,
        rows: &Classes,
        cols: &Classes,
        table: &[u32],
    ) -> io::Result<usize> {
        let occupied = table.iter().filter(|&&x| x != 0).count();
        let dest = &mut self.stream;
        dest.write_all(&self.frame.to_le_bytes())?;
        dest.write_all(&(occupied as u32).to_le_bytes())?;
        dest.write_all(&(n as u64).to_le_bytes())?;
        for (&(d, total), row) in rows.values().iter().zip(table.chunks_exact(cols.len())) {
            ensure(row.iter().sum::<u32>() == total, "row margin")?;
            for (&(e, cm), &z) in cols.values().iter().zip(row) {
                if z != 0 {
                    ensure(
                        u64::from(z) <= u64::from(total / d) * u64::from(cm / e),
                        "simple cell capacity",
                    )?;
                    dest.write_all(&d.to_le_bytes())?;
                    dest.write_all(&e.to_le_bytes())?;
                    dest.write_all(&u64::from(z).to_le_bytes())?;
                }
            }
        }
        Ok(occupied)
    }
}
#[cfg(test)]
mod tests;
