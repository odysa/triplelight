//! Validate a physically ordered independent reference once. Full
//! streams are exhausted even when the first requested page is tiny.
use super::{invalid, Order, Triple};
use std::io::{self, Read};

const MAX_ROWS: usize = 1 << 20;
pub(super) const BUFFER: usize = 1 << 20;
const IMAGE_SLACK: usize = 1 << 20;
const DRIVER_SLACK: usize = 1 << 20;
const USAGE: &str =
    "expected spo|pso IMAGE DISTINCT GRANT_BYTES '*'|P LIMITS full|page [proof|measure]";

pub(super) struct Request {
    pub order: Order,
    pub name: &'static str,
    pub image: String,
    pub n: usize,
    pub grant: usize,
    pub prefix: Option<u64>,
    pub limits: Vec<usize>,
    pub full: bool,
    pub measure: bool,
}

pub(super) struct Budget {
    pub opener: u64,
    pub scratch: usize,
    pub reference: usize,
}

impl Request {
    pub fn parse(args: &[String]) -> io::Result<Self> {
        let [order, image, count, budget, scope, limits, feed, extra @ ..] = args else {
            return Err(invalid(USAGE));
        };
        let (order, name) = match order.as_str() {
            "spo" => ([0, 1, 2], "spo"),
            "pso" => ([1, 0, 2], "pso"),
            _ => return Err(invalid(USAGE)),
        };
        let n = count
            .parse::<u32>()
            .map_err(|_| invalid("expected u32 row count"))? as usize;
        let grant = budget.parse().map_err(|_| invalid("invalid byte grant"))?;
        let prefix = match scope.as_str() {
            "*" => None,
            p if order[0] == 1 => Some(p.parse().map_err(|_| invalid("invalid fixed predicate"))?),
            _ => return Err(invalid("a fixed predicate requires PSO")),
        };
        if limits.len() > 1024 {
            return Err(invalid("limit list is too long"));
        }
        let limits = limits
            .split(',')
            .map(|text| {
                text.parse::<usize>()
                    .map_err(|_| invalid("invalid result limit"))
            })
            .collect::<io::Result<Vec<_>>>()?;
        if limits.len() > 64
            || limits.is_empty()
            || limits[0] == 0
            || !limits.windows(2).all(|ab| ab[0] < ab[1])
            || limits[limits.len() - 1] > MAX_ROWS
        {
            return Err(invalid("expected 1 to 64 increasing limits in 1..=1048576"));
        }
        let full = match feed.as_str() {
            "full" => true,
            "page" if n >= limits[limits.len() - 1] => false,
            _ => return Err(invalid("unknown feed or page exceeds image cardinality")),
        };
        let measure = match extra {
            [] => false,
            [v] if v == "proof" => false,
            [v] if v == "measure" => true,
            _ => return Err(invalid(USAGE)),
        };
        Ok(Self {
            order,
            name,
            image: image.clone(),
            n,
            grant,
            prefix,
            limits,
            full,
            measure,
        })
    }

    pub fn maximum(&self) -> usize {
        self.limits[self.limits.len() - 1].min(self.n)
    }

    pub fn source_count(&self) -> usize {
        if self.full {
            self.n
        } else {
            self.maximum()
        }
    }

    /// Reserve a physical prefix and one temporary predicate vector for
    /// the independent occurrence census. The census does not overlap
    /// timed visits. Keep its allowance out of the query grant anyway.
    pub fn budget(&self, len: usize) -> io::Result<Budget> {
        let reference = 32 * self.maximum();
        let opener = self
            .grant
            .checked_sub(reference + BUFFER + DRIVER_SLACK)
            .ok_or(io::ErrorKind::OutOfMemory)?;
        let scratch = opener
            .checked_sub(IMAGE_SLACK)
            .and_then(|b| b.checked_sub(len))
            .ok_or(io::ErrorKind::OutOfMemory)?;
        Ok(Budget {
            opener: opener as u64,
            scratch,
            reference,
        })
    }
}

pub(super) struct Oracle {
    rows: Vec<Triple>,
    pub matches: usize,
}

impl Oracle {
    pub fn load(request: &Request, source: &mut dyn Read) -> io::Result<Self> {
        let mut rows = Vec::new();
        rows.try_reserve_exact(request.maximum())
            .map_err(|_| io::ErrorKind::OutOfMemory)?;
        let mut previous = None;
        let mut matches = 0;
        for i in 0..request.source_count() {
            let mut raw = [0; 24];
            source
                .read_exact(&mut raw)
                .map_err(|e| io::Error::new(e.kind(), format!("reference row {i}: {e}")))?;
            let key = std::array::from_fn(|j| {
                u64::from_le_bytes(raw[8 * j..8 * j + 8].try_into().unwrap())
            });
            if previous.is_some_and(|prev| prev >= key) {
                return Err(invalid(format!(
                    "non-increasing physical reference at row {i}"
                )));
            }
            previous = Some(key);
            if request.prefix.is_some_and(|p| key[0] != p) {
                if !request.full {
                    return Err(invalid(format!(
                        "reference outside requested predicate at row {i}"
                    )));
                }
                continue;
            }
            matches += 1;
            if rows.len() < request.maximum() {
                rows.push(key);
            }
        }
        loop {
            match source.read(&mut [0]) {
                Ok(0) => break,
                Ok(_) => return Err(invalid("trailing physical reference")),
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        }
        Ok(Self { rows, matches })
    }

    pub fn page(&self, limit: usize) -> &[Triple] {
        &self.rows[..limit.min(self.rows.len())]
    }
}

pub(super) fn census(order: Order, page: &[Triple]) -> (u64, u64) {
    let groups = page.chunk_by(|a, b| a[..2] == b[..2]).count();
    let predicates = if order[0] == 1 {
        page.chunk_by(|a, b| a[0] == b[0]).count()
    } else {
        let mut codes = page.iter().map(|r| r[1]).collect::<Vec<_>>();
        codes.sort_unstable();
        codes.dedup();
        codes.len()
    };
    (groups as u64, predicates as u64)
}
