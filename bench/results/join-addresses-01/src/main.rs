//! Standalone census. Input sorted SPO raw rows only. No query engine,
//! physical-index witness or timing calls.
mod head;
mod ranks;
mod replay;
mod solver;
use solver::{Answer, Column, Solver};
use std::io::{BufWriter, Write};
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
    guards: u64,
    mass: u64,
    all_blocks: u64,
    all_slots: u64,
    all_mass: u64,
    cuts: u64,
    positive_intervals: u64,
    covered: u64,
    identified: u64,
    fixed_keys: u64,
    all_with_key: u64,
    ambiguity_runs: u64,
    entry_intervals: u64,
    entry_mass: u64,
    first: u64,
    first_runs: u64,
    first_key: u64,
    first_positive: u64,
    row_starts: u64,
    interior: u64,
    joint_all: u64,
    joint_cuts: u64,
    joint_cover: u64,
    joint_identified: u64,
    gain_blocks: u64,
    full_mass_blocks: u64,
    zero_blocks: u64,
    first_min: u64,
    entry_min: u64,
    max_entry: u64,
    max_first: u64,
    first_ambiguous: u64,
    first_singleton: u64,
    max_choices: u64,
    first_labels: u64,
    first_width: u64,
    first_pruned_blocks: u64,
    first_improved_blocks: u64,
}
impl Totals {
    const HEADER: &'static str = "outer\ttarget\tinner\tblocks\trows\tslots\tlabels\tguards\tmass\tall_blocks\tall_slots\tall_mass\tcuts\tpositive_intervals\tcovered\tidentified\tfixed_keys\tall_with_key\tambiguity_runs\tentry_intervals\tentry_mass\tfirst\tfirst_runs\tfirst_key\tfirst_positive\trow_starts\tinterior\tjoint_all\tjoint_cuts\tjoint_cover\tjoint_identified\tgain_blocks\tfull_mass_blocks\tzero_blocks\tfirst_min\tentry_min\tmax_entry\tmax_first\tfirst_ambiguous\tfirst_singleton\tmax_choices\tfirst_labels\tfirst_width\tfirst_pruned_blocks\tfirst_improved_blocks";
    fn add(
        &mut self,
        r: &Solver,
        d: usize,
        rows: usize,
        labels: usize,
        whole: u8,
        first: &head::First,
    ) {
        let mask = 1 << d;
        let whole_d = whole & mask != 0;
        let n = r.slots.len() as u64;
        self.blocks += 1;
        self.rows += rows as u64;
        self.slots += n;
        self.labels += labels as u64;
        self.guards += r.guards as u64;
        self.mass += r.total[d];
        self.zero_blocks += u64::from(r.total[d] == 0);
        if whole_d {
            self.all_blocks += 1;
            self.all_slots += n;
            self.all_mass += r.total[d];
        }
        if whole == 3 {
            self.joint_all += r.total[d];
        }
        let mut local = 0;
        for (x, v) in r.slots.iter().enumerate() {
            self.fixed_keys += u64::from(v.rigid);
            if v.known & mask == 0 {
                continue;
            }
            self.cuts += 1;
            let m = v.floor[d] as u64;
            local += m;
            self.positive_intervals += u64::from(m != 0);
            if v.rigid {
                self.identified += m;
                if whole_d {
                    self.all_with_key += m;
                }
            }
            if v.known == 3 {
                self.joint_cuts += 1;
                self.joint_cover += m;
                if v.rigid {
                    self.joint_identified += m;
                }
            }
            if v.entry & mask != 0 {
                self.ambiguity_runs += 1;
                self.entry_intervals += u64::from(m != 0);
                self.entry_mass += m;
                self.entry_min += first.block_min[d] as u64;
                self.max_entry = self.max_entry.max(m);
            }
            if !whole_d {
                if x == 0 {
                    self.first += m;
                    self.first_min += first.block_min[d] as u64;
                    self.max_first = self.max_first.max(m);
                    self.first_singleton += u64::from(first.choices == 1);
                    self.first_ambiguous += u64::from(v.entry & mask != 0);
                    self.max_choices = self.max_choices.max(first.choices as u64);
                    self.first_labels += first.choices as u64;
                    self.first_width += labels as u64;
                    self.first_pruned_blocks += u64::from(first.choices < labels);
                    self.first_improved_blocks += u64::from((first.block_min[d] as u64) < m);
                    self.first_positive += u64::from(m != 0);
                    if v.entry & mask != 0 {
                        self.first_runs += m;
                    }
                    if v.rigid {
                        self.first_key += m;
                    }
                } else if v.head {
                    self.row_starts += m;
                } else {
                    self.interior += m;
                }
            }
        }
        assert!(local <= r.total[d]);
        assert!(!whole_d || local == r.total[d]);
        self.gain_blocks += u64::from(!whole_d && local > 0);
        self.full_mass_blocks += u64::from(!whole_d && local == r.total[d]);
        self.covered += local;
    }
    fn show(&self, p: usize, t: usize, d: usize) {
        print!("{}\t{t}\t{}", PREDS[p], PREDS[d]);
        for x in [
            self.blocks,
            self.rows,
            self.slots,
            self.labels,
            self.guards,
            self.mass,
            self.all_blocks,
            self.all_slots,
            self.all_mass,
            self.cuts,
            self.positive_intervals,
            self.covered,
            self.identified,
            self.fixed_keys,
            self.all_with_key,
            self.ambiguity_runs,
            self.entry_intervals,
            self.entry_mass,
            self.first,
            self.first_runs,
            self.first_key,
            self.first_positive,
            self.row_starts,
            self.interior,
            self.joint_all,
            self.joint_cuts,
            self.joint_cover,
            self.joint_identified,
            self.gain_blocks,
            self.full_mass_blocks,
            self.zero_blocks,
            self.first_min,
            self.entry_min,
            self.max_entry,
            self.max_first,
            self.first_ambiguous,
            self.first_singleton,
            self.max_choices,
            self.first_labels,
            self.first_width,
            self.first_pruned_blocks,
            self.first_improved_blocks,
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
    actual: Vec<u32>,
    counts: Vec<u32>,
    cols: Vec<Column>,
    summary: [Totals; 2],
    head: head::Head,
    checks: [replay::Replay; 2],
    slots: usize,
    target: usize,
}
impl Block {
    fn new(target: usize, p: usize, ord: &HashMap<u64, u32>) -> Self {
        Self {
            target,
            counts: vec![0; G[p]],
            checks: [0, 1].map(|q| replay::Replay::load(p, q, ord)),
            ..Self::default()
        }
    }
    fn flush(&mut self, weights: &[[u32; 2]], scratch: &mut Solver) {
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
        scratch.solve(&self.rows, &mut self.cols);
        check_realization(scratch, &self.actual, weights);
        let first = self.head.certify(&self.rows, &self.cols);
        check_head(scratch, &first);
        let whole = scratch.slots.iter().fold(3, |v, s| v & s.known);
        for d in 0..2 {
            self.checks[d].block(
                scratch,
                d,
                self.summary[d].mass,
                self.summary[d].slots,
                whole & (1 << d) != 0,
            );
            self.summary[d].add(scratch, d, self.rows.len(), self.keys.len(), whole, &first);
        }
        self.rows.clear();
        self.keys.clear();
        self.actual.clear();
        self.slots = 0;
    }
    fn row(&mut self, row: &[u32], weights: &[[u32; 2]], scratch: &mut Solver) {
        // End immediately before or after the first crossing, whichever
        // is closer. Break ties earlier. A row >= target always stands alone.
        if self.slots > 0
            && (row.len() >= self.target || 2 * self.slots + row.len() >= 2 * self.target)
        {
            self.flush(weights, scratch);
        }
        self.rows.push(row.len() as u32);
        self.actual.extend_from_slice(row);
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
        for (d, totals) in self.summary.iter().enumerate() {
            assert_eq!(totals.slots as usize, N[p]);
            assert_eq!(totals.rows as usize, rows);
            assert_eq!(totals.mass, MASS[p][d]);
            assert_eq!(
                totals.covered,
                totals.all_mass + totals.first + totals.row_starts + totals.interior
            );
            totals.show(p, self.target, d);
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

fn census(path: &Path, receipts: &Path) -> io::Result<()> {
    let mut records = BufWriter::new(File::create_new(receipts)?);
    writeln!(records, "outer\ttarget\tinner\trank\tstatus")?;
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
    let mut state = [0, 1].map(|p| TARGETS.map(|t| Block::new(t, p, &ord[p])));
    let mut scratch = Solver::default();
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
            for q in 0..2 {
                block.checks[q].write(&mut records, p, block.target, q, MASS[p][q])?;
            }
        }
    }
    records.flush()
}

// The source filling is available to the audit alone. Verify each entire
// certified interval by checking its start and maximum ordinal.
fn check_realization(solver: &Solver, actual: &[u32], weights: &[[u32; 2]]) {
    assert_eq!(solver.slots.len(), actual.len());
    let mut prefix = [0u64; 2];
    for (slot, &g) in solver.slots.iter().zip(actual) {
        assert!(!slot.rigid || slot.key == g);
        for d in 0..2 {
            let w = weights[g as usize][d];
            if slot.known & (1 << d) != 0 {
                assert_eq!(slot.start[d], prefix[d]);
                assert!(slot.floor[d] <= w);
                assert!(slot.entry & (1 << d) != 0 || slot.floor[d] == w);
            } else {
                assert_eq!(slot.floor[d], 0);
            }
            prefix[d] += w as u64;
        }
    }
    assert_eq!(solver.total, prefix);
}

fn check_head(solver: &Solver, first: &head::First) {
    let v = solver.slots[0];
    assert_eq!(v.known, 3);
    assert_eq!(v.floor, first.minimum);
    assert_eq!(v.rigid, first.choices == 1);
    assert!(!v.rigid || v.key == first.least_key);
}
fn tiny() -> io::Result<()> {
    let mut head = head::Head::default();

    let mut solver = Solver::default();
    let mut seen = 0;
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut words = line
            .split_ascii_whitespace()
            .map(|s| s.parse::<u64>().unwrap());
        let r = words.next().unwrap() as usize;
        let g = words.next().unwrap() as usize;
        assert!((1..=1024).contains(&r) && (1..=1024).contains(&g));
        let rows = words
            .by_ref()
            .take(r)
            .map(|x| u32::try_from(x).unwrap())
            .collect::<Vec<_>>();
        let mut cols = (0..g)
            .map(|key| Column {
                key: key as u32,
                count: u32::try_from(words.next().unwrap()).unwrap(),
                weights: [
                    u32::try_from(words.next().unwrap()).unwrap(),
                    u32::try_from(words.next().unwrap()).unwrap(),
                ],
            })
            .collect::<Vec<_>>();
        solver.solve(&rows, &mut cols);
        let first = head.certify(&rows, &cols);
        check_head(&solver, &first);
        print!(
            "{} {} {} {}",
            solver.total[0], solver.total[1], first.choices, first.least_key
        );
        for v in &solver.slots {
            if v.rigid {
                print!(" {}", v.key);
            } else {
                print!(" -");
            }
            for d in 0..2 {
                if v.known & (1 << d) != 0 {
                    print!(" {} {}", v.start[d], v.floor[d]);
                } else {
                    print!(" - 0");
                }
            }
        }
        while let Some(d) = words.next() {
            assert!(d <= 1);
            let rank = words.next().unwrap();
            match solver.locate(d as usize, rank) {
                Answer::End => print!(" end"),
                Answer::Ambiguous => print!(" ?"),
                Answer::Fixed(x, j, None) => print!(" {x},{j},-"),
                Answer::Fixed(x, j, Some(g)) => print!(" {x},{j},{g}"),
            }
        }
        println!();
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
            let receipts = args.next().expect("new receipt path");
            assert!(args.next().is_none());
            census(Path::new(&p), Path::new(&receipts))
        }
        Some("tiny") => {
            assert!(args.next().is_none());
            tiny()
        }
        _ => Err(io::Error::other("address raw FILE RECEIPTS | address tiny")),
    }
}
