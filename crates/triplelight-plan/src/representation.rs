//! Experimental choices made *after* the executor checks algebra and finds
//! physically equivalent alternatives. Neither estimates nor forcing can
//! bypass storage validation, reservations, cancellation or checked counts.
//! Callers keep their old dispatch when no policy was requested.
use crate::storage::{Encoding, PrefixProfile};
use std::sync::OnceLock;

#[cfg(test)]
mod tests;

// Resolve once so an explicit logger always gets the original complete
// profile. Opening the stream stays lazy until the first actual record.
fn log_path() -> Option<&'static std::ffi::OsStr> {
    static PATH: OnceLock<Option<std::ffi::OsString>> = OnceLock::new();
    PATH.get_or_init(|| std::env::var_os("TL_REPR_LOG"))
        .as_deref()
}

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
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Outcome {
    Planned,
    Accepted,
    Declined,
    Error,
}

/// Estimated cold access. Local payload bytes include reference descriptors.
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
    fn add_access(&mut self, p: PrefixProfile, visits: u64, projected: bool) {
        let blocks = p.blocks().max(1);
        let scale = |amount| {
            (u128::from(amount) * u128::from(visits.min(blocks))).div_ceil(u128::from(blocks))
                as u64
        };
        // The first and last candidate frames can straddle a prefix.
        // Only full interior packed frames are candidates for direct reads.
        let full = if projected && p.encoding() == Encoding::Packed && !p.shared() {
            p.row_bounds().0.saturating_sub(1)
        } else {
            0
        };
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

    /// Initial analytic work units. A larger score means more predicted
    /// work, with no wall-time guarantee. Keep separate from BGP ordering.
    fn score(self) -> u128 {
        const WEIGHTS: [u64; 7] = [2, 1, 8192, 192, 8, 64, 8192];
        self.features()
            .into_iter()
            .zip(WEIGHTS)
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
        self.alternatives.map(Work::score)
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
            let path = log_path()?;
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
        writeln!(
            out,
            concat!(
                r#"{{"schema":"repr-1","shape":"{}","operator":"{:?}","reason":"{:?}","outcome":"{:?}","#,
                r#""inputs":{:?},"exact_inputs":{},"rows":{},"scratch":{},"budget":{},"arms":{},"known":{},"#,
                r#""sampled":{},"shared":{},"packed":{},"adaptive":{},"blocks":{},"local_bytes":{},"#,
                r#""references":{},"features":{:?},"scores":{:?}}}"#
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
            p.references,
            self.alternatives.map(Work::features),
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
            self.scan.add_access(p, p.blocks(), false);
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
            Policy::Auto if rows.score() > factor.score() * 2 => (Operator::Factor, Reason::Cost),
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

    pub fn choose(self, policy: Sweep, budget: Option<u64>) -> Decision<Direction> {
        let mut profiles = Profiles::default();
        let mut price = |roots: u64, profile: Option<PrefixProfile>| {
            profiles.observe(profile);
            let mut work = Work {
                seeks: roots,
                ..Work::default()
            };
            if let Some(p) = profile {
                work.add_access(p, roots, false);
            }
            work
        };
        let first = price(self.sources, self.forward);
        let second = price(self.targets, self.reverse);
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
            Sweep::Auto if second.score() < first.score() => (Direction::ColumnFirst, Reason::Cost),
            Sweep::Auto => (Direction::RowFirst, Reason::Cost),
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
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Access {
    Cursor,
    Packed,
    Auto,
}
impl Access {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "cursor" => Some(Self::Cursor),
            "packed" => Some(Self::Packed),
            "auto" => Some(Self::Auto),
            _ => None,
        }
    }

    fn setting() -> Result<Self, &'static str> {
        static ACCESS: OnceLock<Result<Access, &'static str>> = OnceLock::new();
        *ACCESS.get_or_init(|| {
            let raw = std::env::var_os("TL_REPR_INTERSECT").ok_or("unset")?;
            raw.to_str().and_then(Self::parse).ok_or("unrecognized")
        })
    }

    /// Unset and unrecognized settings preserve the existing storage dispatch.
    pub fn configured() -> Option<Self> {
        Self::setting().ok()
    }

    /// Forced choices and unsupported automatic shapes never consult
    /// costs. An opt-in repr-1 log still receives all original inputs.
    pub fn requires_profiles(self, arms: usize) -> bool {
        (self == Self::Auto && priceable(arms as u64)) || log_path().is_some()
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kernel {
    Cursor,
    Packed,
}

const MAX_ARMS: usize = 8;

fn priceable(arms: u64) -> bool {
    (2..=MAX_ARMS as u64).contains(&arms)
}

/// Bounded candidate state. Admission to the storage kernel, including
/// transient and retained cache reservations, remains with the reader.
#[derive(Default)]
pub struct Intersection {
    arms: [(u64, Option<PrefixProfile>); MAX_ARMS],
    profiles: Profiles,
    estimated: bool,
}

impl Intersection {
    /// Explain planner intent independently of the reader's result.
    /// Never quote the truncated prefix of an oversized fan-in or
    /// substitute zeroes for missing profiles.
    pub fn explain(decision: Option<&Decision<Kernel>>) -> String {
        let Some(d) = decision else {
            let request = Access::setting().err().unwrap_or("not-evaluated");
            return format!("request={request} selected=inherited prices=none");
        };
        // A caller may have supplied a policy directly to choose().
        let request = match (d.reason, d.operator) {
            (Reason::Forced, Kernel::Cursor) => "cursor",
            (Reason::Forced, Kernel::Packed) => "packed",
            _ => "auto",
        };
        let p = d.profiles;
        let head = format!(
            "request={request} selected={:?} reason={:?}",
            d.operator, d.reason
        );
        if !priceable(p.arms) || p.known != p.arms {
            return format!("{head} prices=none");
        }
        let [cursor, packed] = d.scores();
        format!(
            "{head} exact_inputs={} sampled={} cursor_units={cursor} packed_units={packed}",
            d.exact_inputs, p.sampled
        )
    }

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
        let mut packed = Work {
            setup: n,
            seeks: n.saturating_mul(2),
            ..Work::default()
        };
        for &(rows, profile) in arms {
            packed.comparisons = packed.comparisons.saturating_add(rows);
            if let Some(p) = profile {
                // A monotone cursor touches at most one block per candidate.
                // A full posting visits the whole interval once. For skewed
                // inputs a windowed reader can skip unneeded target blocks.
                cursor.add_access(p, smallest, false);
                packed.add_access(p, p.blocks(), true);
            }
        }
        let (operator, reason) = match policy {
            Access::Cursor => (Kernel::Cursor, Reason::Forced),
            Access::Packed => (Kernel::Packed, Reason::Forced),
            Access::Auto if !priceable(n) => (Kernel::Cursor, Reason::Unsupported),
            Access::Auto if self.profiles.known != n => (Kernel::Cursor, Reason::MissingProfile),
            Access::Auto if smallest < 32 || largest < 512 => (Kernel::Cursor, Reason::Cardinality),
            Access::Auto if packed.score() < cursor.score() => (Kernel::Packed, Reason::Cost),
            Access::Auto => (Kernel::Cursor, Reason::Cost),
        };
        Decision {
            operator,
            reason,
            shape: "intersection",
            inputs: [smallest, largest],
            exact_inputs: !self.estimated,
            rows: smallest,
            profiles: self.profiles,
            alternatives: [cursor, packed],
            scratch: 0,
            budget: None,
        }
    }
}
