//! Identical query order for both embedded benchmarks. The legacy protocol
//! groups calls by query. "passes" warms the suite once, then measures the
//! same sequence once. The Python driver launches each block separately.
use std::collections::HashSet;
use std::error::Error;
use std::fs;
use std::path::Path;
use std::time::Instant;

type BenchResult<T> = Result<T, Box<dyn Error>>;

pub struct Passes {
    requests: Vec<String>,
    breadth_first: bool,
    samples: usize,
    count: usize,
    seen: Vec<HashSet<u64>>,
}

impl Passes {
    pub fn new(files: &[String], runs: &str) -> Result<Self, Box<dyn Error>> {
        if files.is_empty() {
            return Err("no queries".into());
        }
        let breadth_first = runs == "passes";
        let samples = if breadth_first {
            2
        } else {
            let n = runs.parse::<usize>()?;
            if n == 0 {
                return Err("need positive runs".into());
            }
            n.checked_add(2).ok_or("too many samples")?
        };
        let count = files.len().checked_mul(samples).ok_or("too many calls")?;
        let requests = files
            .iter()
            .map(fs::read_to_string)
            .collect::<Result<_, _>>()?;
        Ok(Self {
            requests,
            breadth_first,
            samples,
            count,
            seen: vec![HashSet::new(); files.len()],
        })
    }

    /// Match both timing boundaries across engines. Only the query and
    /// full row consumption belong in the primary measurement. Serialization,
    /// comparison and file I/O precede a separate destructor timer.
    pub fn run<T>(
        mut self,
        output: &Path,
        query: impl Fn(&str) -> BenchResult<(T, usize)>,
        fingerprint: impl Fn(&T) -> u64,
        export: impl Fn(&T, &Path) -> BenchResult<()>,
    ) -> BenchResult<()> {
        // The six-field timing protocol accompanies length-delimited bodies.
        // Legacy file dumps and the ordinary passes mode retain five fields.
        let framed = self.breadth_first && std::env::var("TL_EXPORT_PIPE").as_deref() == Ok("1");
        let origin = Instant::now();
        for (index, sample) in self.turns() {
            let text = &self.requests[index];
            let start = Instant::now();
            let (answer, count) = query(text)?;
            let ns = start.elapsed().as_nanos();
            if self.export(index, || fingerprint(&answer)) {
                export(&answer, &output.join(format!("{index}-{sample}.json")))?;
            }
            let before_drop = Instant::now();
            drop(answer);
            let drop_ns = before_drop.elapsed().as_nanos();
            if framed {
                let begin = start.duration_since(origin).as_nanos();
                println!("{index} {sample} {count} {ns} {drop_ns} {begin}");
            } else {
                println!("{index} {sample} {count} {ns} {drop_ns}");
            }
        }
        Ok(())
    }

    fn turns(&self) -> impl Iterator<Item = (usize, usize)> + use<> {
        let queries = self.requests.len();
        let samples = self.samples;
        let passes = self.breadth_first;
        (0..self.count).map(move |n| {
            if passes {
                (n % queries, n / queries)
            } else {
                (n / samples, n % samples)
            }
        })
    }

    // Always export both results in the paired protocol. In the legacy
    // protocol only distinct fingerprints need exporting per process.
    fn export(&mut self, index: usize, fingerprint: impl FnOnce() -> u64) -> bool {
        self.breadth_first || self.seen[index].insert(fingerprint())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn complete_sweeps_export_even_identical_repetitions() {
        let paths = [file!().to_owned(), file!().to_owned()];
        let mut sweep = Passes::new(&paths, "passes").unwrap();
        assert_eq!(
            sweep.turns().collect::<Vec<_>>(),
            [(0, 0), (1, 0), (0, 1), (1, 1)]
        );
        for (i, _) in sweep.turns() {
            assert!(sweep.export(i, || panic!("must not fingerprint")));
        }
        let mut old = Passes::new(&paths, "1").unwrap();
        assert_eq!(
            old.turns().collect::<Vec<_>>(),
            [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]
        );
        assert!(old.export(0, || 0));
        assert!(!old.export(0, || 0));
        assert!(old.export(1, || 0));
        assert!(Passes::new(&paths, "0").is_err());
        assert!(Passes::new(&paths, &usize::MAX.to_string()).is_err());
        assert!(Passes::new(&[], "passes").is_err());
    }
}
