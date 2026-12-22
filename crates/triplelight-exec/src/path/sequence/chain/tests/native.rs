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

    fn run(&mut self, case: usize, policy: ChainMode, file: &mut File) {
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
        let r = counters(&b);
        let a = b.report().unwrap();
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
        writeln!(file, "\t{digest}").unwrap();
    }
}

#[test]
#[ignore = "replay the four schedules on the public graph panel"]
fn anchored_chain_layers() {
    let lines = fs::read_to_string(env::var_os("CHAIN_LAYER_INPUT").unwrap()).unwrap();
    let mut out = File::create_new(env::var_os("CHAIN_LAYER_OUTPUT").unwrap()).unwrap();
    let mut attempts = 0;
    for (i, line) in lines.lines().enumerate() {
        let mut trial = Fixture::parse(line);
        for &policy in &MODES[2..] {
            trial.run(i, policy, &mut out);
            attempts += 1;
        }
    }
    assert_eq!(attempts, 1204);
}
