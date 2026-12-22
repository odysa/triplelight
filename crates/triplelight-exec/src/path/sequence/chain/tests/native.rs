//! A deterministic, in-memory posting source for the public layered
//! traversal fixtures. No RDF dictionary or storage files are opened.
use super::*;
use sha2::{Digest, Sha256};
use std::{
    env,
    fmt::Write as _,
    fs::{self, File},
    io::Write as _,
};

struct Posting {
    rows: Vec<Vec<TermId>>,
    visits: Vec<u64>,
}

impl Probe for Posting {
    fn count(&mut self, _: &[TermId]) -> Result<u64, StorageError> {
        unreachable!()
    }

    fn seek(&mut self, prefix: &[TermId], at: TermId) -> Result<Option<TermId>, StorageError> {
        let from = (prefix[1].0 - 1) as usize;
        if at == UNBOUND {
            self.visits[from] += 1;
        }
        let row = &self.rows[from];
        Ok(row.get(row.partition_point(|id| *id < at)).copied())
    }
}

struct Fixture {
    seeds: Vec<Seed>,
    target: usize,
    index: Posting,
}

impl Fixture {
    fn parse(line: &str) -> Self {
        let mut fields = line
            .split_ascii_whitespace()
            .map(|s| s.parse::<usize>().unwrap());
        let mut field = || fields.next().unwrap();
        let q = field();
        let n = field();
        let target = field();
        assert!((2..=32).contains(&q) && target < n && n <= 4096);
        let mut id = || {
            let x = field();
            assert!(x < n);
            TermId(x as u64 + 1)
        };
        let seeds = (0..q).map(|i| Seed(id(), 1 << i)).collect::<Vec<_>>();
        for (i, s) in seeds.iter().enumerate() {
            assert!(seeds[..i].iter().all(|t| t.0 != s.0));
        }
        let rows = (0..n)
            .map(|_| {
                let width = field();
                assert!(width <= n);
                let row = (0..width)
                    .map(|_| TermId(field() as u64 + 1))
                    .collect::<Vec<_>>();
                assert!(row.windows(2).all(|p| p[0] < p[1]) && row.iter().all(|x| x.0 <= n as u64));
                row
            })
            .collect();
        assert!(fields.next().is_none());
        Self {
            seeds,
            target,
            index: Posting {
                rows,
                visits: vec![0; n],
            },
        }
    }

    fn trial(&mut self, policy: ChainMode) -> (ChainReport, crate::MemoryReport, String) {
        self.index.visits.fill(0);
        let b = budget(policy);
        let scope = Scope {
            graph: &fixture(&[]),
            budget: Some(&b),
            interrupt: None,
        };
        let mut input = scope.list(size_of::<Seed>() as u64);
        input.stage_capacity(self.seeds.len()).unwrap();
        input.values.extend_from_slice(&self.seeds);
        let mut meter = b.begin_chain(None).unwrap();
        let mut stage = Stage {
            wave: Wave::new(&scope),
            output: None,
        };
        let result = stage
            .propagate(&input, &mut self.index, Some(TermId(1)), &mut meter)
            .and_then(|()| stage.wave.transfer(&scope, &mut input, &mut meter));
        let ok = meter.finish(result).is_some();
        drop(meter);
        let mut hash = Sha256::new();
        if ok {
            for &Seed(id, weight) in input.iter() {
                for value in [id.0, weight, self.index.visits[id.0 as usize - 1]] {
                    hash.update(value.to_le_bytes());
                }
            }
        }
        let mut digest = String::new();
        for byte in hash.finalize() {
            write!(&mut digest, "{byte:02x}").unwrap();
        }
        drop(input);
        (counters(&b), b.report().unwrap(), digest)
    }

    fn run(&mut self, case: usize, policy: ChainMode, file: &mut File) {
        let (r, a, digest) = self.trial(policy);
        write!(file, "{case}\t{policy:?}\t{:?}", r.outcome).unwrap();
        for counter in [
            r.work,
            r.seeds,
            r.seeks,
            r.probes,
            r.initialization,
            r.arrivals,
            r.reductions,
            r.transfers,
            r.seed_tests,
            r.alias_work,
            a.peak_reserved_bytes,
            a.admitted_bytes,
            a.reserved_bytes,
            a.refusals,
            self.index.visits[self.target],
        ] {
            write!(file, "\t{counter}").unwrap();
        }
        if policy.paid() {
            for count in [r.raw_choices, r.closed_choices, r.returned] {
                write!(file, "\t{count}").unwrap();
            }
        }
        if policy.sparse() {
            for count in [r.price_work, r.head_matrices, r.return_matrices] {
                write!(file, "\t{count}").unwrap();
            }
        }
        writeln!(file, "\t{digest}").unwrap();
    }
}

fn panel(arms: &[ChainMode]) -> usize {
    let lines = fs::read_to_string(env::var_os("CHAIN_LAYER_INPUT").unwrap()).unwrap();
    let mut out = File::create_new(env::var_os("CHAIN_LAYER_OUTPUT").unwrap()).unwrap();
    let mut attempts = 0;
    for (i, line) in lines.lines().enumerate() {
        let mut trial = Fixture::parse(line);
        for &policy in arms {
            trial.run(i, policy, &mut out);
            attempts += 1;
        }
    }
    attempts
}

#[test]
#[ignore = "replay the four schedules on the public graph panel"]
fn anchored_chain_layers() {
    assert_eq!(panel(&MODES[2..6]), 1204);
}

#[test]
#[ignore = "replay the paid decision and all four pure schedules"]
fn anchored_chain_paid() {
    assert_eq!(panel(&MODES[2..7]), 4475);
}

#[test]
fn paid_choice_preserves_the_selected_queue_order_and_every_mask() {
    for (description, h, arm) in [
        // A forward chain alone needs no second pass.
        ("4 5 4 0 1 2 3  1 1  1 2  1 3  1 4  0", 0, ChainMode::Masked),
        // Exactly one reactivation bit in the middle of the queue.
        (
            "4 6 5 0 1 2 3  1 4  2 0 4  1 3  1 5  1 5  1 1",
            1,
            ChainMode::Masked,
        ),
        // Three distinct bits at a single reactivated source.
        (
            "4 5 4 0 1 2 3  1 1  1 2  1 3  2 0 4  0",
            3,
            ChainMode::ClosedFifo,
        ),
        // Two pending source entries, with a direct frontier on both sides.
        (
            "4 6 5 0 1 2 3  1 4  1 0  1 1  1 5  1 5  1 1",
            2,
            ChainMode::ClosedFifo,
        ),
    ] {
        let mut world = Fixture::parse(description);
        let (r, memory, trace) = world.trial(ChainMode::PaidFifo);
        assert_eq!(r.outcome, ChainOutcome::Complete);
        assert_eq!(r.returned, h);
        assert_eq!(r.closed_choices, u64::from(arm == ChainMode::ClosedFifo));
        assert_eq!(r.raw_choices + r.closed_choices, 1);
        let (fixed, baseline, reference) = world.trial(arm);
        assert_eq!(memory, baseline);
        assert_eq!(trace, reference);
        assert_eq!(
            (r.seeks, r.arrivals, r.probes),
            (fixed.seeks, fixed.arrivals, fixed.probes)
        );
    }
}

#[test]
#[ignore = "compare return-only and full reactivation closure"]
fn anchored_chain_pivots() {
    assert_eq!(panel(&MODES[6..]), 9520);
}
#[test]
fn kernel_prices_preserve_the_complete_cut_and_expose_census_losses() {
    for (text, heads, price) in [
        // Two incomparable return heads. Both occur in pending masks.
        ("4 5 4 0 1 2 3  2 2 3  2 2 3  3 0 1 4  3 0 1 4  0", true, 1),
        // The same two heads now share only late nonhead bits.
        ("4 5 4 0 1 2 3  0  0  3 0 1 4  3 0 1 4  0", false, 1),
        // Five heads and three middle vertices. Inspection costs six
        // units to save five. Always choosing Heads wins by one.
        (
            "6 7 6 0 1 2 3 4 5  0  0  1 0  1 0  1 0  6 0 1 2 3 4 6  0",
            false,
            6,
        ),
    ] {
        let mut world = Fixture::parse(text);
        let [wide, left, right, best] = [
            ChainMode::PaidFifo,
            ChainMode::PaidHeads,
            ChainMode::PaidReturns,
            ChainMode::PaidPivots,
        ]
        .map(|arm| world.trial(arm));
        for (r, ledger, trace) in [&left, &right, &best] {
            assert_eq!(r.outcome, ChainOutcome::Complete);
            assert_eq!(r.closed_choices, 1);
            assert_eq!(ledger, &wide.1);
            assert_eq!(trace, &wide.2);
            assert_eq!(r.seeks, wide.0.seeks);
        }
        assert_eq!(best.0.price_work, price);
        assert_eq!(best.0.head_matrices, u64::from(heads));
        assert_eq!(best.0.return_matrices, u64::from(!heads));
        assert_eq!(best.0.work, left.0.work.min(right.0.work) + price);
        assert!(best.0.work <= wide.0.work);
        if price > 1 {
            assert_eq!(best.0.work, left.0.work + 1);
        }
    }
}
