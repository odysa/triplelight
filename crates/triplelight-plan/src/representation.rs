//! Experimental choices made *after* the executor checks algebra and finds
//! physically equivalent alternatives. Neither estimates nor forcing can
//! bypass storage validation, reservations, cancellation or checked counts.
//! Callers keep their old dispatch when no policy was requested.
use crate::stats::Degree;
use crate::storage::{Encoding, PrefixProfile, TailCache};
use std::sync::OnceLock;

#[cfg(test)]
mod tests;

/// A selection records intent. The executor still has to obtain resources
/// and report whether the chosen implementation actually ran.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    Disabled,
    Forced,
    Unsupported,
    Budget,
    MissingProfile,
    Cardinality,
    Cost,
    Residency,
    Degree,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Planned,
    Accepted,
    Declined,
    Error,
}

// Paired forced choices on one synthetic graph. Keep the initial prices
// for other shapes and for the pre-training automatic intersection policy.
// See bench/results/vldb-representation/initial for all training observations.
type Prices = &'static [u64; 7];
const ANALYTIC: Prices = &[2, 1, 8192, 192, 8, 64, 8192];
const CARDINALITY: Prices = &[0, 0, 0, 128, 4, 64, 32768];
const PHYSICAL: Prices = &[2, 1, 8192, 128, 4, 64, 32768];

/// Estimated logical access. Local payload bytes include reference descriptors.
/// One reference adds a donor read of uncertain size. Decode counts triple
/// rows of checked frames, excluding the direct final-lane comparisons.
#[derive(Default, Debug, Clone, Copy)]
struct Work {
    local: u64,
    decode: u64,
    references: u64,
    seeks: u64,
    comparisons: u64,
    materialized: u64,
    setup: u64,
}

impl Work {
    fn fraction(amount: u64, part: u64, total: u64) -> u64 {
        (u128::from(amount) * u128::from(part.min(total))).div_ceil(u128::from(total.max(1))) as u64
    }

    fn add_access(&mut self, p: PrefixProfile, visits: u64, lanes: u64) {
        let scale = |amount| Self::fraction(amount, visits, p.blocks());
        // Only the interior is known to contain complete frames. Distribute
        // the eligible local and donor lanes proportionally over that span.
        let full = Self::fraction(p.row_bounds().0.saturating_sub(1), lanes, p.blocks());
        let decoded = p.decoded_rows().saturating_sub(full);
        self.local = self.local.saturating_add(scale(p.local_bytes()));
        self.decode = self
            .decode
            .saturating_add(scale(decoded).saturating_mul(24));
        self.references = self.references.saturating_add(scale(p.references()));
    }

    fn features(self) -> [u64; 7] {
        [
            self.local,
            self.decode,
            self.references,
            self.seeks,
            self.comparisons,
            self.materialized,
            self.setup,
        ]
    }

    /// Relative work units, with no wall-time guarantee.
    fn score(self, prices: Prices) -> u128 {
        self.features()
            .into_iter()
            .zip(*prices)
            .map(|(x, weight)| u128::from(x) * u128::from(weight))
            .sum()
    }
}

#[derive(Default, Debug, Clone, Copy)]
struct Profiles {
    arms: u64,
    known: u64,
    sampled: u64,
    shared: u64,
    packed: u64,
    adaptive: u64,
    blocks: u64,
    local: u64,
    references: u64,
    available: u64,
    reusable: u64,
    resident: u64,
    cached: u64,
    projectable: u64,
}

impl Profiles {
    fn observe(&mut self, profile: Option<PrefixProfile>) {
        self.arms = self.arms.saturating_add(1);
        let Some(p) = profile else { return };
        self.known += 1;
        self.sampled += u64::from(p.sampled());
        self.shared += u64::from(p.shared());
        self.packed += u64::from(p.encoding() == Encoding::Packed);
        self.adaptive += u64::from(p.encoding() == Encoding::Adaptive);
        self.blocks = self.blocks.saturating_add(p.blocks());
        self.local = self.local.saturating_add(p.local_bytes());
        self.references = self.references.saturating_add(p.references());
        self.available += u64::from(p.tail_cache() != TailCache::Unavailable);
        self.reusable += u64::from(matches!(
            p.tail_cache(),
            TailCache::Resident | TailCache::Reusable
        ));
        self.resident += u64::from(p.tail_cache() == TailCache::Resident);
        self.cached = self.cached.saturating_add(p.cached_blocks());
        self.projectable = self.projectable.saturating_add(p.projectable_blocks());
    }
}

#[derive(Debug, Clone, Copy)]
pub struct Decision<T> {
    operator: T,
    reason: Reason,
    shape: &'static str,
    inputs: [u64; 2],
    rows: u64,
    exact_inputs: bool,
    profiles: Profiles,
    alternatives: [Work; 2],
    degrees: Option<[Degree; 2]>,
    prices: Prices,
    scratch: u64,
    budget: Option<u64>,
}

impl<T: Copy + std::fmt::Debug> Decision<T> {
    pub fn operator(&self) -> T {
        self.operator
    }
    pub fn reason(&self) -> Reason {
        self.reason
    }
    /// Saturating estimate of unfolded star rows or endpoint pairs.
    /// For an intersection, the size of its smallest input.
    pub fn rows(&self) -> u64 {
        self.rows
    }

    /// Predicted work of the two alternatives in documented order.
    pub fn scores(&self) -> [u128; 2] {
        self.alternatives.map(|work| work.score(self.prices))
    }

    pub fn record(&self) {
        self.record_outcome(Outcome::Planned);
    }

    /// An opt-in diagnostic stream with no keys, terms or query text.
    /// Do not enable in timing runs. Errors here must never alter answers.
    pub fn record_outcome(&self, outcome: Outcome) {
        use std::fs::{File, OpenOptions};
        use std::sync::Mutex;
        static LOG: OnceLock<Option<Mutex<File>>> = OnceLock::new();
        let Some(file) = LOG.get_or_init(|| {
            let path = std::env::var_os("TL_REPR_LOG")?;
            match OpenOptions::new().create(true).append(true).open(path) {
                Ok(file) => Some(Mutex::new(file)),
                Err(e) => {
                    eprintln!("TL_REPR_LOG open failed: {e}");
                    None
                }
            }
        }) else {
            return;
        };
        if let Ok(mut file) = file.lock()
            && let Err(e) = self.write(&mut *file, outcome)
        {
            eprintln!("TL_REPR_LOG write failed: {e}");
        }
    }

    fn write(&self, out: &mut impl std::io::Write, outcome: Outcome) -> std::io::Result<()> {
        let p = self.profiles;
        let budget = self.budget.map_or_else(|| "null".into(), |b| b.to_string());
        let degree = self.degrees.map(|d| {
            format!(
                r#"{{"rows":{:?},"roots":{:?},"exact":{:?}}}"#,
                d.map(Degree::rows),
                d.map(Degree::roots),
                d.map(Degree::exact)
            )
        });
        writeln!(
            out,
            concat!(
                r#"{{"schema":"repr-1","shape":"{}","operator":"{:?}","reason":"{:?}","outcome":"{:?}","#,
                r#""inputs":{:?},"exact_inputs":{},"rows":{},"scratch":{},"budget":{},"arms":{},"known":{},"#,
                r#""sampled":{},"shared":{},"packed":{},"adaptive":{},"blocks":{},"local_bytes":{},"#,
                r#""available":{},"reusable":{},"resident":{},"cached_blocks":{},"projectable_blocks":{},"#,
                r#""references":{},"degree":{},"features":{:?},"prices":{:?},"scores":{:?}}}"#
            ),
            self.shape,
            self.operator,
            self.reason,
            outcome,
            self.inputs,
            self.exact_inputs,
            self.rows,
            self.scratch,
            budget,
            p.arms,
            p.known,
            p.sampled,
            p.shared,
            p.packed,
            p.adaptive,
            p.blocks,
            p.local,
            p.available,
            p.reusable,
            p.resident,
            p.cached,
            p.projectable,
            p.references,
            degree.as_deref().unwrap_or("null"),
            self.alternatives.map(Work::features),
            self.prices,
            self.scores()
        )
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Policy {
    Off,
    Rows,
    Factor,
    Auto,
}
impl Policy {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "off" => Some(Self::Off),
            "rows" => Some(Self::Rows),
            "factor" => Some(Self::Factor),
            "auto" => Some(Self::Auto),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Operator {
    Current,
    Rows,
    Factor,
}

/// A factor may stream branch counts instead of expanding all witnesses.
/// The caller supplies a shape-specific estimate of the unfolded count.
pub struct Star {
    roots: u64,
    rows: u64,
    scratch: u64,
    inputs: u64,
    scan: Work,
    profiles: Profiles,
}

impl Star {
    pub fn new(root_count: u64, estimated_rows: u64, scratch_bytes: u64) -> Self {
        Self {
            roots: root_count,
            rows: estimated_rows,
            scratch: scratch_bytes,
            inputs: 0,
            scan: Work::default(),
            profiles: Profiles::default(),
        }
    }

    #[must_use]
    pub fn arm(mut self, rows: u64, profile: Option<PrefixProfile>) -> Self {
        self.inputs = self.inputs.saturating_add(rows);
        self.profiles.observe(profile);
        if let Some(p) = profile {
            self.scan.add_access(p, p.blocks(), 0);
        }
        self
    }

    /// Only force row materialization when explicitly requested. The
    /// existing executor can already shortcut a number of count shapes.
    pub fn choose(self, policy: Policy, budget: Option<u64>) -> Decision<Operator> {
        let rows = Work {
            materialized: self.rows,
            ..Work::default()
        };
        let factor = Work {
            setup: self.profiles.arms,
            comparisons: self.inputs,
            materialized: self.roots,
            ..self.scan
        };
        let (operator, reason) = match policy {
            Policy::Off => (Operator::Current, Reason::Disabled),
            Policy::Rows => (Operator::Rows, Reason::Forced),
            _ if budget.is_some_and(|b| self.scratch > b) => (Operator::Current, Reason::Budget),
            Policy::Factor => (Operator::Factor, Reason::Forced),
            Policy::Auto if self.profiles.arms < 2 => (Operator::Current, Reason::Unsupported),
            Policy::Auto if self.profiles.known != self.profiles.arms => {
                (Operator::Current, Reason::MissingProfile)
            }
            Policy::Auto if rows.score(ANALYTIC) > factor.score(ANALYTIC) * 2 => {
                (Operator::Factor, Reason::Cost)
            }
            Policy::Auto => (Operator::Current, Reason::Cost),
        };
        Decision {
            operator,
            reason,
            shape: "star",
            inputs: [self.roots, self.inputs],
            exact_inputs: false,
            rows: self.rows,
            scratch: self.scratch,
            budget,
            profiles: self.profiles,
            alternatives: [rows, factor],
            degrees: None,
            prices: ANALYTIC,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Sweep {
    Off,
    Row,
    Column,
    Auto,
}
impl Sweep {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "off" => Some(Self::Off),
            "row" => Some(Self::Row),
            "column" => Some(Self::Column),
            "auto" => Some(Self::Auto),
            _ => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Direction {
    RowFirst,
    ColumnFirst,
    Fallback,
}

/// Choose orientation only. Both directions still advance unconditionally
/// in a paired round. Reversing the sweep must transpose demands and reverse
/// the path. The score prices root probes, never the number of certificates.
pub struct Rectangle {
    sources: u64,
    targets: u64,
    scratch: u64,
    forward: Option<PrefixProfile>,
    reverse: Option<PrefixProfile>,
    degrees: Option<[Degree; 2]>,
}

impl Rectangle {
    /// `sources` and `targets` are distinct endpoint counts, before weighting.
    pub fn new(sources: u64, targets: u64, scratch_bytes: u64) -> Self {
        Self {
            sources,
            targets,
            scratch: scratch_bytes,
            forward: None,
            reverse: None,
            degrees: None,
        }
    }

    #[must_use]
    pub fn directions(
        mut self,
        forward: Option<PrefixProfile>,
        reverse: Option<PrefixProfile>,
    ) -> Self {
        self.forward = forward;
        self.reverse = reverse;
        self
    }

    /// Optional statistics for a single predicate on the same snapshot.
    /// Match directions to the supplied profiles, including on inverse paths.
    /// The caller controls the experiment and checks the active graph.
    #[must_use]
    pub fn degrees(mut self, forward: Option<Degree>, reverse: Option<Degree>) -> Self {
        self.degrees = forward.zip(reverse).map(|(a, b)| [a, b]);
        self
    }

    fn matched_degrees(&self) -> Option<[Degree; 2]> {
        let [forward, reverse] = self.degrees?;
        if forward.rows() != reverse.rows() {
            return None;
        }
        for p in [self.forward?, self.reverse?] {
            let (lo, hi) = p.row_bounds();
            if !(lo..=hi).contains(&forward.rows()) {
                return None;
            }
        }
        self.degrees
    }

    pub fn choose(self, policy: Sweep, budget: Option<u64>) -> Decision<Direction> {
        let degrees = if policy == Sweep::Auto {
            self.matched_degrees()
        } else {
            None
        };
        let mut profiles = Profiles::default();
        let mut price = |roots: u64, profile: Option<PrefixProfile>, degree: Option<Degree>| {
            profiles.observe(profile);
            let mut work = Work {
                seeks: roots,
                ..Work::default()
            };
            if let Some(p) = profile {
                let mut visits = roots;
                if let Some(d) = degree {
                    // Assume participating roots have average degree. The
                    // initial seek covers the first neighbor. Additional
                    // neighbors can cross frames at the mean frame density.
                    let edges = Work::fraction(d.rows(), roots, d.roots());
                    let extra = edges.saturating_sub(roots.min(d.roots()));
                    visits =
                        visits.saturating_add(Work::fraction(p.blocks(), extra, p.decoded_rows()));
                    work.comparisons = edges;
                }
                work.add_access(p, visits, 0);
            }
            work
        };
        let first = price(self.sources, self.forward, degrees.map(|d| d[0]));
        let second = price(self.targets, self.reverse, degrees.map(|d| d[1]));
        let (operator, reason) = match policy {
            Sweep::Off => (Direction::Fallback, Reason::Disabled),
            _ if budget.is_some_and(|b| self.scratch > b) => (Direction::Fallback, Reason::Budget),
            Sweep::Row => (Direction::RowFirst, Reason::Forced),
            Sweep::Column => (Direction::ColumnFirst, Reason::Forced),
            Sweep::Auto if profiles.known != 2 => {
                let direction = if self.targets < self.sources {
                    Direction::ColumnFirst
                } else {
                    Direction::RowFirst
                };
                (direction, Reason::Cardinality)
            }
            Sweep::Auto => {
                let direction = if second.score(ANALYTIC) < first.score(ANALYTIC) {
                    Direction::ColumnFirst
                } else {
                    Direction::RowFirst
                };
                (
                    direction,
                    if degrees.is_some() {
                        Reason::Degree
                    } else {
                        Reason::Cost
                    },
                )
            }
        };
        Decision {
            operator,
            reason,
            shape: "rectangle",
            inputs: [self.sources, self.targets],
            exact_inputs: true,
            rows: self.sources.saturating_mul(self.targets),
            scratch: self.scratch,
            budget,
            profiles,
            alternatives: [first, second],
            degrees: self.degrees,
            prices: ANALYTIC,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Access {
    Cursor,
    Packed,
    Auto,
    Cardinality,
    Calibrated,
    Adaptive,
}
impl Access {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "cursor" => Some(Self::Cursor),
            "packed" => Some(Self::Packed),
            "auto" => Some(Self::Auto),
            "cardinality" => Some(Self::Cardinality),
            "calibrated" => Some(Self::Calibrated),
            "adaptive" => Some(Self::Adaptive),
            _ => None,
        }
    }

    /// Unset preserves the executor's existing storage experiment switches.
    pub fn configured() -> Option<Self> {
        static ACCESS: OnceLock<Option<Access>> = OnceLock::new();
        *ACCESS.get_or_init(|| Self::parse(&std::env::var("TL_REPR_INTERSECT").ok()?))
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kernel {
    Cursor,
    Packed,
}

/// Bounded candidate state. Admission to the storage kernel, including
/// transient and retained cache reservations, remains with the reader.
#[derive(Default)]
pub struct Intersection {
    arms: [(u64, Option<PrefixProfile>); 8],
    profiles: Profiles,
    estimated: bool,
}

impl Intersection {
    /// Reuse the executor's counts if known. With only directory metadata
    /// take the midpoint of the two fence bounds. Never probe for a cost.
    #[must_use]
    pub fn arm(mut self, rows: Option<u64>, profile: Option<PrefixProfile>) -> Self {
        self.estimated |= rows.is_none();
        if let Some(arm) = self.arms.get_mut(self.profiles.arms as usize) {
            let estimate = || {
                profile.map_or(0, |p| {
                    let (lo, hi) = p.row_bounds();
                    lo.midpoint(hi)
                })
            };
            *arm = (rows.unwrap_or_else(estimate), profile);
        }
        self.profiles.observe(profile);
        self
    }

    pub fn choose(self, policy: Access) -> Decision<Kernel> {
        let n = self.profiles.arms;
        let arms = &self.arms[..n.min(self.arms.len() as u64) as usize];
        let smallest = arms.iter().map(|a| a.0).min().unwrap_or(0);
        let largest = arms.iter().map(|a| a.0).max().unwrap_or(0);
        let mut cursor = Work {
            seeks: smallest.saturating_mul(n.saturating_sub(1)),
            comparisons: smallest,
            ..Work::default()
        };
        let prices = match policy {
            Access::Cardinality => CARDINALITY,
            Access::Adaptive | Access::Calibrated => PHYSICAL,
            _ => ANALYTIC,
        };
        let adaptive = policy == Access::Adaptive;
        let physical = matches!(policy, Access::Adaptive | Access::Calibrated);
        let mut packed = Work::default();
        for &(rows, profile) in arms {
            if adaptive && profile.is_some_and(|p| p.tail_cache() == TailCache::Resident) {
                // A complete posting avoids rebuilding this arm. A concurrent
                // eviction changes the price, never the executor's checks.
                packed.comparisons = packed.comparisons.saturating_add(smallest);
            } else {
                packed.setup += 1;
                packed.seeks += 2;
                packed.comparisons = packed.comparisons.saturating_add(rows);
                if let Some(p) = profile {
                    let lanes = if physical {
                        p.projectable_blocks()
                    } else if p.encoding() == Encoding::Packed && !p.shared() {
                        p.blocks()
                    } else {
                        0
                    };
                    packed.add_access(p, p.blocks(), lanes);
                }
            }
            if let Some(p) = profile {
                // A monotone seek stream can revisit decoded blocks via the
                // shared cache. The packed reader streams its own payloads.
                let visits = smallest.min(p.blocks());
                let cold = if adaptive {
                    Work::fraction(visits, p.blocks() - p.cached_blocks(), p.blocks())
                } else {
                    visits
                };
                cursor.add_access(p, cold, 0);
            }
        }
        let (operator, reason) = match policy {
            Access::Cursor => (Kernel::Cursor, Reason::Forced),
            Access::Packed => (Kernel::Packed, Reason::Forced),
            _ if n == 0 || n > 8 || (n == 1 && policy == Access::Auto) => {
                (Kernel::Cursor, Reason::Unsupported)
            }
            _ if self.profiles.known != n => (Kernel::Cursor, Reason::MissingProfile),
            Access::Cardinality | Access::Calibrated | Access::Adaptive
                if self.profiles.available != n =>
            {
                (Kernel::Cursor, Reason::Unsupported)
            }
            Access::Adaptive if self.profiles.resident == n => (Kernel::Packed, Reason::Residency),
            _ if smallest < 32 || largest < 512 => (Kernel::Cursor, Reason::Cardinality),
            _ if packed.score(prices) < cursor.score(prices) => (Kernel::Packed, Reason::Cost),
            _ => (Kernel::Cursor, Reason::Cost),
        };
        Decision {
            operator,
            reason,
            shape: "intersection",
            inputs: [smallest, largest],
            exact_inputs: !self.estimated && n <= 8,
            rows: smallest,
            profiles: self.profiles,
            alternatives: [cursor, packed],
            degrees: None,
            prices,
            scratch: 0,
            budget: None,
        }
    }
}
