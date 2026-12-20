//! Identical query order for both embedded benchmarks. The legacy protocol
//! groups calls by query. "passes" warms the suite once, then measures the
//! same sequence once. The Python driver launches each block separately.
use std::collections::HashSet;
use std::error::Error;
use std::fs;

pub struct Passes {
    pub requests: Vec<String>,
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

    pub fn turns(&self) -> impl Iterator<Item = (usize, usize)> + use<> {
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
    pub fn export(&mut self, index: usize, fingerprint: impl FnOnce() -> u64) -> bool {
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
