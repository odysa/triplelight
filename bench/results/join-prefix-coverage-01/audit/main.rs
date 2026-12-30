//! Independent census. It examines an actual assignment with alternating
//! edges, and sees neither the original implementation nor its outputs.
mod exchange;

use exchange::{Cell, Observation};
use std::collections::{BTreeMap, HashMap};
use std::fs::File;
use std::io::{self, BufRead, BufWriter, Read, Write};
use std::path::Path;

const PROFILES: [&str; 3] = ["106", "279", "both"];
const KINDS: [&str; 7] = [
    "uniform_unique",
    "uniform_mobile",
    "mixed_unique",
    "mixed_mobile_exact",
    "mixed_mobile_displaced",
    "mixed_mobile_different",
    "all",
];
const HEADER: &str = concat!(
    "outer\ttarget\tprofile\tkind\tblocks\trows\tslots\tlabels\tbands\tmobile_bands\t",
    "mobile_rows\tmobile_slots\tbridges\tpositive106\tpositive279\tboth\tmass106\tmass279\t",
    "positive_blocks106\tpositive_blocks279\tboth_blocks\teither_blocks\tmarginal_bits\t",
    "id_bits\tweight_bits\tover_blocks\tsingle_blocks\tmax_slots"
);
const P: [u64; 2] = [106, 279];
const WITNESS_HEADER: &str =
    "outer\tstart\tword\tleft106\tleft279\tmiddle106\tmiddle279\tright106\tright279";

#[derive(Default)]
struct Sweep {
    target: usize,
    ends: Vec<usize>,
    cells: Vec<usize>,
    start: u64,
    totals: [[[u64; 24]; 7]; 3],
    examples: Vec<String>,
}

impl Sweep {
    fn flush(&mut self, p: usize, axis: &[Cell]) {
        if self.cells.is_empty() {
            return;
        }
        let cells: Vec<_> = self.cells.iter().map(|&x| &axis[x]).collect();
        let inspection = Observation::inspect(&self.ends, &cells, axis.len());
        for (d, &kind) in inspection.kind.iter().enumerate() {
            let values = inspection.fields(self.ends.len(), cells.len(), self.target, d);
            for category in [kind, 6] {
                let total = &mut self.totals[d][category];
                for j in 0..23 {
                    total[j] += values[j];
                }
                total[23] = total[23].max(values[23]);
            }
        }
        if self.target == 4 && self.ends == [2, 4] && inspection.kind[2] == 4 {
            let mut active = self.cells.clone();
            active.sort_unstable();
            active.dedup();
            if let [i, j, k] = active[..] {
                let [a, b] = axis[i].weights;
                let [c, d] = axis[j].weights;
                let [e, f] = axis[k].weights;
                let word: String = self
                    .cells
                    .iter()
                    .map(|x| char::from(b'0' + active.binary_search(x).unwrap() as u8))
                    .collect();
                let start = self.start;
                self.examples.push(format!(
                    "{}\t{start}\t{word}\t{a}\t{b}\t{c}\t{d}\t{e}\t{f}",
                    P[p]
                ));
            }
        }
        self.start += self.cells.len() as u64;
        self.cells.clear();
        self.ends.clear();
    }

    fn row(&mut self, p: usize, axis: &[Cell], row: &[usize]) {
        let n = self.cells.len();
        let t = self.target;
        if row.len() >= t || (n + row.len() >= t && t - n <= n + row.len() - t) {
            self.flush(p, axis);
        }
        self.cells.extend_from_slice(row);
        self.ends.push(self.cells.len());
        if self.cells.len() >= t {
            self.flush(p, axis);
        }
    }

    fn write(&self, p: usize, out: &mut impl Write) -> io::Result<()> {
        for (d, name) in PROFILES.iter().enumerate() {
            for (k, category) in KINDS.iter().enumerate() {
                write!(out, "{}\t{}\t{name}\t{category}", P[p], self.target)?;
                for count in self.totals[d][k] {
                    write!(out, "\t{count}")?;
                }
                writeln!(out)?;
            }
        }
        Ok(())
    }
}

fn scan(path: &Path, mut step: impl FnMut(u64, usize, u64)) -> io::Result<()> {
    let mut file = File::open(path)?;
    let mut size = file.metadata()?.len() as usize;
    if size != 279_825_720 {
        return Err(io::Error::other("unexpected SPO size"));
    }
    let mut previous = [0; 3];
    let mut count = [0_usize; 2];
    let mut group = vec![0_u8; 24 * 16384];
    while size > 0 {
        let bytes = size.min(group.len());
        file.read_exact(&mut group[..bytes])?;
        size -= bytes;
        for triple in group[..bytes].chunks_exact(24) {
            let next = [0, 8, 16].map(|i| u64::from_le_bytes(triple[i..i + 8].try_into().unwrap()));
            let [s, p, o] = next;
            assert!(next > previous && (1..=92_498_623).contains(&s));
            assert!((1..=33_580_954).contains(&o) || (126_079_578..=398_376_239).contains(&o));
            previous = next;
            let which = P.iter().position(|&x| x == p).expect("unknown property");
            count[which] += 1;
            step(s, which, o);
        }
    }
    assert_eq!(file.read(&mut [0])?, 0);
    assert_eq!(count, [8_531_447, 3_127_958]);
    Ok(())
}

fn census(path: &Path, examples: &Path) -> io::Result<()> {
    let mut frequency = BTreeMap::<u64, [u32; 2]>::new();
    scan(path, |_, p, o| frequency.entry(o).or_default()[p] += 1)?;
    let mut rank: [HashMap<u64, usize>; 2] = Default::default();
    let mut axes: [Vec<Cell>; 2] = Default::default();
    for (o, pair) in frequency {
        for p in 0..2 {
            if pair[p] != 0 {
                let i = axes[p].len();
                rank[p].insert(o, i);
                axes[p].push(Cell {
                    rank: i,
                    weights: pair,
                });
            }
        }
    }
    assert_eq!([axes[0].len(), axes[1].len()], [16_096, 131_063]);
    let mut sweeps = P.map(|_| {
        [4, 16, 64, 256, 1024].map(|target| Sweep {
            target,
            ..Sweep::default()
        })
    });
    let mut pending = None;
    let mut row = Vec::new();
    let mut close = |p: usize, row: &[usize]| {
        for sweep in &mut sweeps[p] {
            sweep.row(p, &axes[p], row);
        }
    };
    scan(path, |s, p, o| {
        if pending != Some((s, p)) {
            if let Some((_, index)) = pending {
                close(index, &row);
            }
            pending = Some((s, p));
            row.clear();
        }
        row.push(rank[p][&o]);
    })?;
    close(pending.unwrap().1, &row);

    let mut out = BufWriter::new(io::stdout().lock());
    let mut witnesses = BufWriter::new(File::create_new(examples)?);
    writeln!(out, "{HEADER}")?;
    writeln!(witnesses, "{WITNESS_HEADER}")?;
    for (p, runs) in sweeps.iter_mut().enumerate() {
        for sweep in runs {
            sweep.flush(p, &axes[p]);
            sweep.write(p, &mut out)?;
            for entry in &sweep.examples {
                writeln!(witnesses, "{entry}")?;
            }
        }
    }
    out.flush()?;
    witnesses.flush()
}

// For the finite oracle, construct one realization by assigning each
// successive row to the largest remaining column demands.
fn tiny() -> io::Result<()> {
    let mut seen = 0;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_whitespace().map(|s| s.parse::<u32>().unwrap());
        let r = fields.next().unwrap() as usize;
        let m = fields.next().unwrap() as usize;
        assert!((1..=16).contains(&r) && (1..=16).contains(&m));
        let mut sizes: Vec<_> = fields.by_ref().take(r).map(|v| v as usize).collect();
        let mut demand = Vec::new();
        let mut axis = Vec::new();
        for rank in 0..m {
            let count = fields.next().unwrap();
            assert!(count > 0);
            demand.push(count);
            axis.push(Cell {
                rank,
                weights: [fields.next().unwrap(), fields.next().unwrap()],
            });
        }
        assert!(fields.next().is_none());
        sizes.sort_unstable_by(|a, b| b.cmp(a));
        let mut ends = Vec::new();
        let mut cells = Vec::new();
        let mut order: Vec<_> = (0..m).collect();
        for width in sizes {
            assert!((1..=m).contains(&width));
            order.sort_unstable_by_key(|&i| (std::cmp::Reverse(demand[i]), i));
            order[..width].sort_unstable();
            for &i in &order[..width] {
                assert!(demand[i] != 0);
                demand[i] -= 1;
                cells.push(&axis[i]);
            }
            ends.push(cells.len());
        }
        assert!(demand.iter().all(|&x| x == 0));
        let result = Observation::inspect(&ends, &cells, m);
        let [a, b, c] = result.kind;
        let [x, y, z] = result.residual;
        println!(
            "{a} {b} {c} {} {} {} {} {x} {y} {z}",
            result.mobile_rows, result.mobile_slots, result.margin, result.ids
        );
        seen += 1;
    }
    assert!(seen != 0);
    Ok(())
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    match args.as_slice() {
        [cmd] if cmd == "tiny" => tiny(),
        [cmd, input, cases] if cmd == "raw" => census(Path::new(input), Path::new(cases)),
        _ => Err(io::Error::other("expected tiny or raw SPO NEW_WITNESSES")),
    }
}
