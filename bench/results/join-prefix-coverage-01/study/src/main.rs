//! Census on the authenticated raw SPO extraction with two streaming passes.
//! Run without clocks. Externally pin source SHA-256 before and after.
mod bands;

use bands::{Column, KINDS, PROFILES, Results, Scratch};
use std::{
    collections::HashMap,
    env,
    fs::File,
    io::{self, BufRead, Read},
    path::Path,
};
const PREDS: [u64; 2] = [106, 279];
const TARGETS: [usize; 5] = [4, 16, 64, 256, 1024];
const N: [usize; 2] = [8_531_447, 3_127_958];
const G: [usize; 2] = [16_096, 131_063];
const MASS: [[u64; 2]; 2] = [
    [3_798_059_560_441, 368_869_491],
    [368_869_491, 1_682_487_280_540],
];

#[derive(Default, Clone, Copy)]
struct Totals {
    blocks: u64,
    rows: u64,
    slots: u64,
    labels: u64,
    bands: u64,
    mobile_bands: u64,
    mobile_rows: u64,
    mobile_slots: u64,
    bridges: u64,
    positive: [u64; 2],
    both: u64,
    mass: [u64; 2],
    positive_blocks: [u64; 2],
    both_blocks: u64,
    either_blocks: u64,
    margins: u64,
    ids: u64,
    residual: u64,
    over: u64,
    single: u64,
    max: u64,
}
impl Totals {
    const HEADER: &'static str = "outer\ttarget\tprofile\tkind\tblocks\trows\tslots\tlabels\tbands\tmobile_bands\tmobile_rows\tmobile_slots\tbridges\tpositive106\tpositive279\tboth\tmass106\tmass279\tpositive_blocks106\tpositive_blocks279\tboth_blocks\teither_blocks\tmarginal_bits\tid_bits\tweight_bits\tover_blocks\tsingle_blocks\tmax_slots";
    fn add(&mut self, b: &Results, d: usize, rows: u64, n: u64, labels: u64, target: usize) {
        self.blocks += 1;
        self.rows += rows;
        self.slots += n;
        self.labels += labels;
        self.bands += b.bands;
        self.mobile_bands += b.mobile_bands;
        self.mobile_rows += b.mobile_rows;
        self.mobile_slots += b.mobile_edges;
        self.bridges += b.bridge_labels;
        for k in 0..2 {
            self.positive[k] += b.positives[k];
            self.mass[k] += b.mass[k];
            self.positive_blocks[k] += u64::from(b.mass[k] > 0);
        }
        self.both += b.both;
        self.both_blocks += u64::from(b.mass[0] > 0 && b.mass[1] > 0);
        self.either_blocks += u64::from(b.mass[0] > 0 || b.mass[1] > 0);
        self.margins += b.margins;
        self.ids += b.ids;
        self.residual += b.exceptions[d];
        self.over += u64::from(n > target as u64);
        self.single += u64::from(rows == 1);
        self.max = self.max.max(n);
    }
    fn show(&self, p: usize, target: usize, profile: usize, kind: &str) {
        print!("{}\t{}\t{}\t{}", PREDS[p], target, PROFILES[profile], kind);
        for x in [
            self.blocks,
            self.rows,
            self.slots,
            self.labels,
            self.bands,
            self.mobile_bands,
            self.mobile_rows,
            self.mobile_slots,
            self.bridges,
            self.positive[0],
            self.positive[1],
            self.both,
            self.mass[0],
            self.mass[1],
            self.positive_blocks[0],
            self.positive_blocks[1],
            self.both_blocks,
            self.either_blocks,
            self.margins,
            self.ids,
            self.residual,
            self.over,
            self.single,
            self.max,
        ] {
            print!("\t{x}");
        }
        println!();
    }
}

#[derive(Default)]
struct Block {
    rows: Vec<u32>,
    keys: Vec<u32>,
    counts: Vec<u32>,
    cols: Vec<Column>,
    summary: [[Totals; 7]; 3],
    slots: usize,
    target: usize,
}
impl Block {
    fn new(target: usize, groups: usize) -> Self {
        Self {
            target,
            counts: vec![0; groups],
            ..Self::default()
        }
    }
    fn flush(&mut self, weights: &[[u32; 2]], scratch: &mut Scratch) {
        if self.slots == 0 {
            return;
        }
        self.cols.clear();
        for &key in &self.keys {
            self.cols.push(Column {
                key,
                count: std::mem::take(&mut self.counts[key as usize]),
                weights: weights[key as usize],
            });
        }
        let b = scratch.solve(&mut self.rows, &mut self.cols, weights.len() as u32);
        for d in 0..3 {
            for kind in [b.kind[d], 6] {
                self.summary[d][kind].add(
                    &b,
                    d,
                    self.rows.len() as u64,
                    self.slots as u64,
                    self.keys.len() as u64,
                    self.target,
                );
            }
        }
        self.rows.clear();
        self.keys.clear();
        self.slots = 0;
    }
    fn row(&mut self, row: &[u32], weights: &[[u32; 2]], scratch: &mut Scratch) {
        // End immediately before or after the first crossing, whichever
        // is closer. Break ties earlier. A row >= target always stands alone.
        if self.slots > 0
            && (row.len() >= self.target || 2 * self.slots + row.len() >= 2 * self.target)
        {
            self.flush(weights, scratch);
        }
        self.rows.push(row.len() as u32);
        self.slots += row.len();
        for &key in row {
            let c = &mut self.counts[key as usize];
            if *c == 0 {
                self.keys.push(key);
            }
            *c += 1;
        }
        if self.slots >= self.target {
            self.flush(weights, scratch);
        }
    }
    fn print(&self, p: usize, rows: usize) {
        let first = &self.summary[0][6];
        assert_eq!(first.slots as usize, N[p]);
        assert_eq!(first.mass, MASS[p]);
        assert_eq!(first.rows as usize, rows);
        for (d, totals) in self.summary.iter().enumerate() {
            for (k, name) in KINDS.iter().chain([&"all"]).enumerate() {
                totals[k].show(p, self.target, d, name);
            }
        }
    }
}

fn read(path: &Path, mut visit: impl FnMut(u64, usize, u64)) -> io::Result<()> {
    let mut source = File::open(path)?;
    let n = N[0] + N[1];
    if source.metadata()?.len() != 24 * n as u64 {
        return Err(io::Error::other("unexpected source length"));
    }
    let mut remaining = n;
    let mut previous = None;
    let mut buf = vec![0; 24 * 32768];
    while remaining > 0 {
        let count = remaining.min(buf.len() / 24);
        source.read_exact(&mut buf[..24 * count])?;
        for t in buf[..24 * count].chunks_exact(24) {
            let part = |i| u64::from_le_bytes(t[i..i + 8].try_into().unwrap());
            let (s, p, o) = (part(0), part(8), part(16));
            assert!(previous.is_none_or(|last| last < (s, p, o)));
            previous = Some((s, p, o));
            let d = match p {
                106 => 0,
                279 => 1,
                _ => panic!("unregistered predicate"),
            };
            visit(s, d, o);
        }
        remaining -= count;
    }
    assert_eq!(source.read(&mut buf)?, 0);
    Ok(())
}

fn census(path: &Path) -> io::Result<()> {
    let mut freq = HashMap::<u64, [u32; 2]>::new();
    let mut edges = [0; 2];
    read(path, |_, p, o| {
        freq.entry(o).or_default()[p] += 1;
        edges[p] += 1;
    })?;
    assert_eq!(edges, N);
    // Alignment uses common HDT IDs. Local ordinals preserve increasing O.
    let mut order = freq.keys().copied().collect::<Vec<_>>();
    order.sort_unstable();
    let mut ord = [HashMap::with_capacity(G[0]), HashMap::with_capacity(G[1])];
    let mut weights = [Vec::with_capacity(G[0]), Vec::with_capacity(G[1])];
    for key in order {
        let w = freq[&key];
        for p in 0..2 {
            if w[p] > 0 {
                ord[p].insert(key, weights[p].len() as u32);
                weights[p].push(w);
            }
        }
    }
    drop(freq);
    let mut state = G.map(|g| TARGETS.map(|t| Block::new(t, g)));
    let mut scratch = Scratch::default();
    let mut current = None;
    let mut row = Vec::new();
    let mut n_rows = [0; 2];
    let mut deliver = |p: usize, r: &[u32]| {
        assert!(!r.is_empty() && r.is_sorted());
        n_rows[p] += 1;
        for block in &mut state[p] {
            block.row(r, &weights[p], &mut scratch);
        }
    };
    read(path, |s, p, o| {
        if current != Some((s, p)) {
            if let Some((_, old)) = current {
                deliver(old, &row);
                row.clear();
            }
            current = Some((s, p));
        }
        row.push(ord[p][&o]);
    })?;
    deliver(current.unwrap().1, &row);
    println!("{}", Totals::HEADER);
    for p in 0..2 {
        assert_eq!(weights[p].len(), G[p]);
        for block in &mut state[p] {
            block.flush(&weights[p], &mut scratch);
            block.print(p, n_rows[p]);
        }
    }
    Ok(())
}

// Test-only line protocol for the independent finite oracle.
fn tiny() -> io::Result<()> {
    let mut scratch = Scratch::default();
    let mut seen = 0usize;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut numbers = line
            .split_ascii_whitespace()
            .map(|s| s.parse::<u32>().unwrap());
        let r = numbers.next().unwrap() as usize;
        let g = numbers.next().unwrap();
        assert!(r > 0 && r <= 1000 && g > 0 && g <= 1000);
        let mut rows = numbers.by_ref().take(r).collect::<Vec<_>>();
        let mut cols = (0..g)
            .map(|key| Column {
                key,
                count: numbers.next().unwrap(),
                weights: [numbers.next().unwrap(), numbers.next().unwrap()],
            })
            .collect::<Vec<_>>();
        assert!(numbers.next().is_none());
        let v = scratch.solve(&mut rows, &mut cols, g);
        println!(
            "{} {} {} {} {} {} {} {} {} {}",
            v.kind[0],
            v.kind[1],
            v.kind[2],
            v.mobile_rows,
            v.mobile_edges,
            v.margins,
            v.ids,
            v.exceptions[0],
            v.exceptions[1],
            v.exceptions[2]
        );
        seen += 1;
    }
    assert!(seen > 0);
    Ok(())
}

fn main() -> io::Result<()> {
    let mut args = env::args_os().skip(1);
    match args.next().and_then(|s| s.into_string().ok()).as_deref() {
        Some("raw") => {
            let p = args.next().expect("raw file");
            assert!(args.next().is_none());
            census(Path::new(&p))
        }
        Some("tiny") => {
            assert!(args.next().is_none());
            tiny()
        }
        _ => Err(io::Error::other("profiles raw FILE | profiles tiny")),
    }
}
