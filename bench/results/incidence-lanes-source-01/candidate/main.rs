//! Read-only experiment on attested TLCRS001 images. See README.md.
mod degree;
mod histogram;
mod join;
mod mapping;
mod stream;
mod wire;

use std::{
    error::Error,
    io::{self, BufWriter, Write},
    path::Path,
    time::Instant,
};
use wire::{Catalog, Frame, Reads};

type Result<T> = std::result::Result<T, Box<dyn Error>>;

#[inline]
fn ensure(ok: bool, message: &'static str) -> Result<()> {
    if ok { Ok(()) } else { Err(message.into()) }
}

fn filled<T: Clone>(n: usize, value: T) -> Result<Vec<T>> {
    let mut data = Vec::new();
    data.try_reserve_exact(n)?;
    data.resize(n, value);
    Ok(data)
}

#[derive(Clone, Copy)]
#[repr(u8)]
enum Policy {
    Scan = 1,
    Guard = 2,
    Subjects = 3,
    Ends = 4,
    Hist = 5,
    Stream = 6,
    Anchors = 7,
    Joint = 8,
    Ones = 9,
    Mode = 10,
    Combined = 11,
    Stage256 = 12,
    Stage2048 = 13,
    Hybrid256 = 14,
    Hybrid2048 = 15,
    Simple = 16,
}

impl Policy {
    /// The physical width zero denotes the unbuffered implementation.
    /// Resolve once per frame, before any source values have been decoded.
    fn plan(self, n: usize, g: usize, b: usize) -> (Self, usize) {
        let simple = if 4 * g > n { Self::Joint } else { Self::Guard };
        let heavy = b == 18 && n >= 1 << 26 && 4 * g < n;
        match self {
            Self::Stage256 => (Self::Joint, 256),
            Self::Stage2048 => (Self::Joint, 2048),
            Self::Hybrid256 if heavy => (Self::Joint, 256),
            Self::Hybrid2048 if heavy => (Self::Joint, 2048),
            Self::Hybrid256 | Self::Hybrid2048 | Self::Simple => (simple, 0),
            other => (other, 0),
        }
    }

    fn guards(self) -> bool {
        !matches!(self, Self::Scan | Self::Ones | Self::Mode)
    }

    fn packed_subjects(self) -> bool {
        matches!(self, Self::Subjects | Self::Stream | Self::Joint)
    }

    fn packed_ends(self) -> bool {
        matches!(self, Self::Ends | Self::Stream | Self::Joint)
    }
}

#[derive(Default)]
struct Cost {
    s: Reads,
    e: Reads,
    h: Reads,
    beta: u64,
    cells: usize,
    fields: usize,
    inverse_words: usize,
    straddles: usize,
    neighbor_words: u64,
    equal: usize,
    uniform: usize,
    complete: usize,
    singleton_frame: usize,
    regular_frame: usize,
    tiles_bytes: usize,
    blocks_bytes: usize,
    lane_bytes: usize,
    mode_bytes: usize,
    long_objects: usize,
    s_fast: u64,
    e_fast: u64,
    skipped_groups: u64,
    skipped_ones: u64,
    a_span: u64,
    a_fetches: u64,
    stage_width: usize,
    stage_bytes: usize,
    stage_items: usize,
    stage_batches: usize,
    stage_reads: usize,
    stage_writes: usize,
    stage_reuse: usize,
}

impl Cost {
    fn check(&self, f: &Frame<'_>, policy: Policy) -> Result<()> {
        ensure(
            self.equal
                + self.uniform
                + self.complete
                + self.fields
                + self.singleton_frame
                + self.regular_frame
                == f.n,
            "field accounting",
        )?;
        ensure(
            self.s.values == f.n as u64
                && self.inverse_words <= f.inverse.len()
                && self.inverse_words <= self.fields + self.straddles
                && self.neighbor_words <= self.fields as u64,
            "counter invariant",
        )?;
        if matches!(policy, Policy::Scan) {
            ensure(
                self.fields == f.n && self.inverse_words == f.inverse.len(),
                "scan coverage",
            )?;
        }
        ensure(
            self.s_fast <= self.s.values
                && self.e_fast <= self.e.values
                && self.skipped_ones <= self.equal as u64
                && self.skipped_groups <= self.skipped_ones
                && self.a_span <= self.a_fetches
                && self.a_span <= (f.walk.len() + f.samples.len()) as u64
                && self.s.span <= self.s.fetches
                && self.e.span <= self.e.fetches
                && self.h.span <= self.h.fetches
                && self.h.span <= f.histogram.len() as u64,
            "packed stream counters",
        )?;
        if !matches!(policy, Policy::Scan | Policy::Mode | Policy::Combined) {
            ensure(self.fields <= 2 * (f.n - f.g), "singleton bound")?;
        }
        let (_, width) = policy.plan(f.n, f.g, f.b);
        if width > 0 && self.singleton_frame == 0 && self.regular_frame == 0 {
            let batches: usize = (0..f.q)
                .map(|j| ((f.n - (j << f.b)).min(1 << f.b)).div_ceil(width))
                .sum();
            ensure(
                self.stage_width == width
                    && self.stage_bytes == f.q * width * size_of::<u32>()
                    && self.stage_items == f.n
                    && self.stage_batches == batches
                    && self.stage_reads == f.n
                    && self.stage_writes == f.n
                    && self.stage_reuse == self.fields + self.straddles - self.inverse_words,
                "staged lane accounting",
            )?;
        } else {
            ensure(
                self.columns()[32..].iter().all(|&n| n == 0),
                "unexpected staged work",
            )?;
        }
        Ok(())
    }

    fn scratch(&self) -> usize {
        self.tiles_bytes
            + self.blocks_bytes
            + (self.lane_bytes + self.stage_bytes).max(self.mode_bytes)
    }

    fn columns(&self) -> [u128; 39] {
        [
            self.beta as u128,
            self.s.values as u128,
            self.s.span as u128,
            self.s.fetches as u128,
            self.e.values as u128,
            self.e.span as u128,
            self.e.fetches as u128,
            self.h.values as u128,
            self.h.span as u128,
            self.h.fetches as u128,
            self.cells as u128,
            self.fields as u128,
            self.inverse_words as u128,
            self.straddles as u128,
            self.neighbor_words as u128,
            self.equal as u128,
            self.uniform as u128,
            self.complete as u128,
            self.singleton_frame as u128,
            self.regular_frame as u128,
            self.tiles_bytes as u128,
            self.blocks_bytes as u128,
            self.lane_bytes as u128,
            self.mode_bytes as u128,
            self.long_objects as u128,
            self.scratch() as u128,
            self.s_fast as u128,
            self.e_fast as u128,
            self.skipped_groups as u128,
            self.skipped_ones as u128,
            self.a_span as u128,
            self.a_fetches as u128,
            self.stage_width as u128,
            self.stage_bytes as u128,
            self.stage_items as u128,
            self.stage_batches as u128,
            self.stage_reads as u128,
            self.stage_writes as u128,
            self.stage_reuse as u128,
        ]
    }
}

struct Row {
    p: u64,
    n: usize,
    g: usize,
    answer: u128,
    b: usize,
    ns: u128,
    cost: Cost,
}

// The independent receipt gate accounts for every in-memory row.
const _: () = assert!(size_of::<Row>() == 368);

const HEADER: &str = concat!(
    "pass\tpredicate\tn\tg\tanswer\tb\tns\tpass_ns\treceipt_heap\tcatalog_words\t",
    "beta\ts_values\ts_span\ts_fetches\te_values\te_span\te_fetches\th_values\th_span\th_fetches\t",
    "cells\tfields\tinverse_words\tstraddles\tneighbor_words\tequal\tuniform\tcomplete\t",
    "singleton_frame\tregular_frame\ttiles_bytes\tblocks_bytes\tlane_bytes\tmode_bytes\tlong_objects\tscratch_bytes\t",
    "s_fast\te_fast\tskipped_groups\tskipped_ones\ta_span\ta_fetches\t",
    "stage_width\tstage_bytes\tstage_items\tstage_batches\tstage_reads\tstage_writes\tstage_reuse\tvariant",
);

fn collect<const TRACE: bool>(
    image: &mapping::Image<'_>,
    policy: Policy,
    passes: usize,
) -> Result<()> {
    let mut stdout = BufWriter::with_capacity(64 << 10, io::stdout().lock());
    writeln!(stdout, "{HEADER}")?;
    for pass in 0..passes {
        image.check()?;
        let begin = (!TRACE).then(Instant::now);
        let catalog = Catalog::read(image.words())?;
        let mut rows = Vec::new();
        rows.try_reserve_exact(catalog.count)?;
        catalog.walk(|f| {
            let mut cost = Cost::default();
            let start = (!TRACE).then(Instant::now);
            let answer = join::execute::<TRACE>(&f, policy, &mut cost)?;
            let ns = start.map_or(0, |t| t.elapsed().as_nanos());
            if TRACE {
                cost.check(&f, policy)?;
            }
            ensure(
                answer >= f.n as u128 && answer <= (f.n as u128).pow(2),
                "answer range",
            )?;
            rows.push(Row {
                p: f.predicate,
                n: f.n,
                g: f.g,
                answer,
                b: f.b,
                ns,
                cost,
            });
            Ok(())
        })?;
        let pass_ns = begin.map_or(0, |t| t.elapsed().as_nanos());
        image.check()?;
        ensure(!rows.is_empty(), "no inverse frames")?;
        let heap = rows.capacity() * size_of::<Row>();
        // Four footer words, four directory and fifteen descriptor words
        // for every predicate, nine axes + nine singleton words per I frame.
        let catalog_words = 4 + 19 * catalog.count + 18 * rows.len();
        for r in rows {
            write!(
                stdout,
                "{pass}\t{}\t{}\t{}\t{}\t{}\t{}\t{pass_ns}\t{heap}\t{catalog_words}",
                r.p, r.n, r.g, r.answer, r.b, r.ns
            )?;
            for x in r.cost.columns() {
                write!(stdout, "\t{x}")?;
            }
            writeln!(stdout, "\t{}", policy as u8)?;
        }
        stdout.flush()?;
    }
    image.check()
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().collect();
    ensure(
        args.len() == 5,
        "expected IMAGE scan|guard|subjects|ends|hist|stream|anchors|joint|ones|mode|combined|stage256|stage2048|hybrid256|hybrid2048|simple trace|time PASSES",
    )?;
    let policy = match args[2].as_str() {
        "scan" => Policy::Scan,
        "ones" => Policy::Ones,
        "guard" => Policy::Guard,
        "mode" => Policy::Mode,
        "combined" => Policy::Combined,
        "subjects" => Policy::Subjects,
        "ends" => Policy::Ends,
        "hist" => Policy::Hist,
        "stream" => Policy::Stream,
        "anchors" => Policy::Anchors,
        "joint" => Policy::Joint,
        "stage256" => Policy::Stage256,
        "stage2048" => Policy::Stage2048,
        "hybrid256" => Policy::Hybrid256,
        "hybrid2048" => Policy::Hybrid2048,
        "simple" => Policy::Simple,
        _ => return Err("unknown policy".into()),
    };
    let passes = args[4].parse::<usize>()?;
    ensure((1..=8).contains(&passes), "passes outside [1,8]")?;
    // SAFETY: operational contract requires an immutable, attested input
    // generation, no concurrent writers, and the supervisor's file lock.
    let image = unsafe { mapping::Image::open(Path::new(&args[1]))? };
    match args[3].as_str() {
        "trace" => collect::<true>(&image, policy, passes),
        "time" => collect::<false>(&image, policy, passes),
        _ => Err("unknown run kind".into()),
    }
}
