//! Experiment controls and the wire vocabulary shared by the scheduler
//! and its private, opt-in diagnostics. Nothing here identifies a query.
use std::{path::PathBuf, sync::OnceLock};
use crate::model::TermId;

pub(super) type Pair = (TermId, TermId);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Price { Balanced = 0, One = 1, Four = 4, Sixteen = 16 }

impl Price {
    /// No statistics scan. Each role has an append-only u32 root directory.
    pub(super) fn current(self, (sources, targets): (usize, usize)) -> u32 {
        match self {
            Self::Balanced => {
                let n = sources.max(targets);
                debug_assert!(n > 0 && n <= u32::MAX as usize);
                ((n - 1) as u32).isqrt() + 1
            }
            p => p as u32,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Opening {
    Forward, Reverse, Reuse, Degree, Direct,
    Fence { reverse: bool, degree: bool },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Assistance {
    Paired, Meeting, Half, Quarter,
    Guarded, GuardedQuarter, GuardedSparse, Cited,
}

impl Assistance {
    pub(super) fn guarded(self) -> bool {
        matches!(self, Self::Guarded | Self::GuardedQuarter | Self::GuardedSparse | Self::Cited)
    }

    pub(super) fn interval(self) -> u8 {
        match self {
            Self::Paired | Self::Meeting | Self::Guarded | Self::Cited => 1,
            Self::Half => 2,
            Self::Quarter | Self::GuardedQuarter => 4,
            Self::GuardedSparse => 16,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Contacts { Axis, Cross, Both }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Tariff { Events, Items, Equal, Four, Sixteen }

impl Tariff {
    /// A private event has integral unit or zero cost. Only the posting
    /// can carry fractional progress into the next dependency graph.
    pub(super) fn prices(self) -> (u32, u32) {
        match self {
            Self::Events => (0, 1),
            Self::Items => (1, 0),
            Self::Equal => (1, 1),
            Self::Four => (4, 1),
            Self::Sixteen => (16, 1),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Cycle { Transfer, Descent, Both, Priced, Anchor, Reserve }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Mode {
    Cycle { wide: bool, rule: Cycle },
    Bid { wide: bool, tariff: Tariff },
    Sink { wide: bool, solo: bool }, Spokes { wide: bool, contacts: Contacts }, Assist(Assistance), Frontier, WideFrontier, Cited, WideCited,
    Observe, ObserveOrder, Forward, Reverse, Heuristic, Independent, Paired, Meeting, Auto, Hub, Two, Deferred(Opening),
    Cover { reverse: bool }, Matched,
    Seal { meeting: bool },
    Residual { meeting: bool, relay: bool },
    Arena { meeting: bool, seal: bool },
    Weighted { meeting: bool, price: Price },
    Shared { meeting: bool, advance: bool },
}

impl Mode {
    pub(super) fn tariff(self) -> Option<Tariff> {
        match self {
            Self::Cycle { rule: Cycle::Priced, .. } => Some(Tariff::Four),
            Self::Bid { tariff, .. } => Some(tariff),
            _ => None,
        }
    }

    pub(super) fn staged(self) -> bool {
        self.dependent() || matches!(self, Self::Cover { .. } | Self::Matched)
    }

    pub(super) fn dependent(self) -> bool {
        matches!(self, Self::Sink { .. } | Self::Bid { .. } | Self::Cycle { .. })
    }

    pub(super) fn cites(self) -> bool {
        self.dependent() || matches!(self, Self::Spokes { .. } | Self::Cited | Self::WideCited | Self::Assist(Assistance::Cited))
    }

    pub(super) fn frontier(self) -> Option<usize> {
        match self {
            Self::Cited | Self::Frontier => Some(4),
            Self::WideCited | Self::WideFrontier => Some(16),
            _ => None,
        }
    }

    pub(super) fn posts(self) -> bool {
        matches!(self, Self::Shared { .. } | Self::Seal { .. } | Self::Arena { .. } | Self::Weighted { .. })
    }

    fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "observe" => Self::Observe,
            "observe-order" => Self::ObserveOrder,
            "forward" => Self::Forward,
            "reverse" => Self::Reverse,
            "heuristic" => Self::Heuristic,
            "independent" => Self::Independent,
            "paired" => Self::Paired,
            "meeting" => Self::Meeting,
            "cover" => Self::Cover { reverse: false },
            "cover-reverse" => Self::Cover { reverse: true },
            "matched" => Self::Matched,
            "auto" => Self::Auto,
            "defer-forward" => Self::Deferred(Opening::Forward),
            "defer-reverse" => Self::Deferred(Opening::Reverse),
            "defer-reuse" => Self::Deferred(Opening::Reuse),
            "defer-degree" => Self::Deferred(Opening::Degree),
            "defer-direct" => Self::Deferred(Opening::Direct),
            "balanced-paired" => Self::Weighted { meeting: false, price: Price::Balanced },
            "weighted1-paired" => Self::Weighted { meeting: false, price: Price::One },
            "balanced-meeting" => Self::Weighted { meeting: true, price: Price::Balanced },
            "weighted1-meeting" => Self::Weighted { meeting: true, price: Price::One },
            "weighted4-paired" => Self::Weighted { meeting: false, price: Price::Four },
            "weighted4-meeting" => Self::Weighted { meeting: true, price: Price::Four },
            "weighted16-paired" => Self::Weighted { meeting: false, price: Price::Sixteen },
            "weighted16-meeting" => Self::Weighted { meeting: true, price: Price::Sixteen },
            "arena-paired" => Self::Arena { meeting: false, seal: false },
            "arena-meeting" => Self::Arena { meeting: true, seal: false },
            "arena-seal-paired" => Self::Arena { meeting: false, seal: true },
            "arena-seal-meeting" => Self::Arena { meeting: true, seal: true },
            "closure-paired" => Self::Residual { meeting: false, relay: false },
            "closure-meeting" => Self::Residual { meeting: true, relay: false },
            "bid1-events" => Self::Bid { wide: false, tariff: Tariff::Events },
            "bid1-items" => Self::Bid { wide: false, tariff: Tariff::Items },
            "bid1-1" => Self::Bid { wide: false, tariff: Tariff::Equal },
            "bid1-4" => Self::Bid { wide: false, tariff: Tariff::Four },
            "bid1-16" => Self::Bid { wide: false, tariff: Tariff::Sixteen },
            "bid4-events" => Self::Bid { wide: true, tariff: Tariff::Events },
            "bid4-items" => Self::Bid { wide: true, tariff: Tariff::Items },
            "bid4-1" => Self::Bid { wide: true, tariff: Tariff::Equal },
            "bid4-4" => Self::Bid { wide: true, tariff: Tariff::Four },
            "bid4-16" => Self::Bid { wide: true, tariff: Tariff::Sixteen },
            "cycle-transfer1" => Self::Cycle { wide: false, rule: Cycle::Transfer },
            "cycle-descent1" => Self::Cycle { wide: false, rule: Cycle::Descent },
            "cycle-both1" => Self::Cycle { wide: false, rule: Cycle::Both },
            "cycle-priced1" => Self::Cycle { wide: false, rule: Cycle::Priced },
            "cycle-anchor1" => Self::Cycle { wide: false, rule: Cycle::Anchor },
            "cycle-reserve1" => Self::Cycle { wide: false, rule: Cycle::Reserve },
            "cycle-transfer4" => Self::Cycle { wide: true, rule: Cycle::Transfer },
            "cycle-descent4" => Self::Cycle { wide: true, rule: Cycle::Descent },
            "cycle-both4" => Self::Cycle { wide: true, rule: Cycle::Both },
            "cycle-priced4" => Self::Cycle { wide: true, rule: Cycle::Priced },
            "cycle-anchor4" => Self::Cycle { wide: true, rule: Cycle::Anchor },
            "cycle-reserve4" => Self::Cycle { wide: true, rule: Cycle::Reserve },
            "sink1" => Self::Sink { wide: false, solo: false },
            "solo1" => Self::Sink { wide: false, solo: true },
            "sink4" => Self::Sink { wide: true, solo: false },
            "solo4" => Self::Sink { wide: true, solo: true },
            "spokes1" => Self::Spokes { wide: false, contacts: Contacts::Both },
            "spokes4" => Self::Spokes { wide: true, contacts: Contacts::Both },
            "seed-axis1" => Self::Spokes { wide: false, contacts: Contacts::Axis },
            "seed-axis4" => Self::Spokes { wide: true, contacts: Contacts::Axis },
            "seed-cross1" => Self::Spokes { wide: false, contacts: Contacts::Cross },
            "seed-cross4" => Self::Spokes { wide: true, contacts: Contacts::Cross },
            "cited4" => Self::Cited,
            "cited16" => Self::WideCited,
            "guarded-cited" => Self::Assist(Assistance::Cited),
            "frontier4" => Self::Frontier,
            "frontier16" => Self::WideFrontier,
            "guarded" => Self::Assist(Assistance::Guarded),
            "guarded4" => Self::Assist(Assistance::GuardedQuarter),
            "guarded16" => Self::Assist(Assistance::GuardedSparse),
            "assist-paired" => Self::Assist(Assistance::Paired),
            "assist-meeting" => Self::Assist(Assistance::Meeting),
            "assist-half" => Self::Assist(Assistance::Half),
            "assist-quarter" => Self::Assist(Assistance::Quarter),
            "relay-paired" => Self::Residual { meeting: false, relay: true },
            "relay-meeting" => Self::Residual { meeting: true, relay: true },
            "seal-paired" => Self::Seal { meeting: false },
            "seal-meeting" => Self::Seal { meeting: true },
            "memo-paired" => Self::Shared { meeting: false, advance: false },
            "memo-meeting" => Self::Shared { meeting: true, advance: false },
            "union-paired" => Self::Shared { meeting: false, advance: true },
            "union-meeting" => Self::Shared { meeting: true, advance: true },
            "fence-free-forward" => Self::Deferred(Opening::Fence { reverse: false, degree: false }),
            "fence-free-reverse" => Self::Deferred(Opening::Fence { reverse: true, degree: false }),
            "fence-degree-forward" => Self::Deferred(Opening::Fence { reverse: false, degree: true }),
            "fence-degree-reverse" => Self::Deferred(Opening::Fence { reverse: true, degree: true }),
            _ => return None,
        })
    }

    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Observe => "observe",
            Self::ObserveOrder => "observe-order",
            Self::Bid { wide: false, tariff: Tariff::Events } => "bid1-events",
            Self::Bid { wide: false, tariff: Tariff::Items } => "bid1-items",
            Self::Bid { wide: false, tariff: Tariff::Equal } => "bid1-1",
            Self::Bid { wide: false, tariff: Tariff::Four } => "bid1-4",
            Self::Bid { wide: false, tariff: Tariff::Sixteen } => "bid1-16",
            Self::Bid { wide: true, tariff: Tariff::Events } => "bid4-events",
            Self::Bid { wide: true, tariff: Tariff::Items } => "bid4-items",
            Self::Bid { wide: true, tariff: Tariff::Equal } => "bid4-1",
            Self::Bid { wide: true, tariff: Tariff::Four } => "bid4-4",
            Self::Bid { wide: true, tariff: Tariff::Sixteen } => "bid4-16",
            Self::Cycle { wide: false, rule: Cycle::Transfer } => "cycle-transfer1",
            Self::Cycle { wide: false, rule: Cycle::Descent } => "cycle-descent1",
            Self::Cycle { wide: false, rule: Cycle::Both } => "cycle-both1",
            Self::Cycle { wide: false, rule: Cycle::Priced } => "cycle-priced1",
            Self::Cycle { wide: false, rule: Cycle::Anchor } => "cycle-anchor1",
            Self::Cycle { wide: false, rule: Cycle::Reserve } => "cycle-reserve1",
            Self::Cycle { wide: true, rule: Cycle::Transfer } => "cycle-transfer4",
            Self::Cycle { wide: true, rule: Cycle::Descent } => "cycle-descent4",
            Self::Cycle { wide: true, rule: Cycle::Both } => "cycle-both4",
            Self::Cycle { wide: true, rule: Cycle::Priced } => "cycle-priced4",
            Self::Cycle { wide: true, rule: Cycle::Anchor } => "cycle-anchor4",
            Self::Cycle { wide: true, rule: Cycle::Reserve } => "cycle-reserve4",
            Self::Sink { wide: false, solo: false } => "sink1",
            Self::Sink { wide: false, solo: true } => "solo1",
            Self::Sink { wide: true, solo: false } => "sink4",
            Self::Sink { wide: true, solo: true } => "solo4",
            Self::Spokes { wide: false, contacts: Contacts::Both } => "spokes1",
            Self::Spokes { wide: true, contacts: Contacts::Both } => "spokes4",
            Self::Spokes { wide: false, contacts: Contacts::Axis } => "seed-axis1",
            Self::Spokes { wide: true, contacts: Contacts::Axis } => "seed-axis4",
            Self::Spokes { wide: false, contacts: Contacts::Cross } => "seed-cross1",
            Self::Spokes { wide: true, contacts: Contacts::Cross } => "seed-cross4",
            Self::Cited => "cited4",
            Self::WideCited => "cited16",
            Self::Assist(Assistance::Cited) => "guarded-cited",
            Self::Frontier => "frontier4",
            Self::WideFrontier => "frontier16",
            Self::Assist(Assistance::Guarded) => "guarded",
            Self::Assist(Assistance::GuardedQuarter) => "guarded4",
            Self::Assist(Assistance::GuardedSparse) => "guarded16",
            Self::Assist(Assistance::Paired) => "assist-paired",
            Self::Assist(Assistance::Meeting) => "assist-meeting",
            Self::Assist(Assistance::Half) => "assist-half",
            Self::Assist(Assistance::Quarter) => "assist-quarter",
            Self::Forward => "forward",
            Self::Reverse => "reverse",
            Self::Heuristic => "heuristic",
            Self::Independent => "independent",
            Self::Paired => "paired",
            Self::Meeting => "meeting",
            Self::Cover { reverse: false } => "cover",
            Self::Cover { reverse: true } => "cover-reverse",
            Self::Matched => "matched",
            Self::Auto => "auto",
            Self::Deferred(Opening::Forward) => "defer-forward",
            Self::Deferred(Opening::Reverse) => "defer-reverse",
            Self::Deferred(Opening::Reuse) => "defer-reuse",
            Self::Deferred(Opening::Degree) => "defer-degree",
            Self::Deferred(Opening::Direct) => "defer-direct",
            Self::Weighted { meeting: false, price: Price::Balanced } => "balanced-paired",
            Self::Weighted { meeting: false, price: Price::One } => "weighted1-paired",
            Self::Weighted { meeting: true, price: Price::Balanced } => "balanced-meeting",
            Self::Weighted { meeting: true, price: Price::One } => "weighted1-meeting",
            Self::Weighted { meeting: false, price: Price::Four } => "weighted4-paired",
            Self::Weighted { meeting: true, price: Price::Four } => "weighted4-meeting",
            Self::Weighted { meeting: false, price: Price::Sixteen } => "weighted16-paired",
            Self::Weighted { meeting: true, price: Price::Sixteen } => "weighted16-meeting",
            Self::Arena { meeting: false, seal: false } => "arena-paired",
            Self::Arena { meeting: true, seal: false } => "arena-meeting",
            Self::Arena { meeting: false, seal: true } => "arena-seal-paired",
            Self::Arena { meeting: true, seal: true } => "arena-seal-meeting",
            Self::Residual { meeting: false, relay: false } => "closure-paired",
            Self::Residual { meeting: true, relay: false } => "closure-meeting",
            Self::Residual { meeting: false, relay: true } => "relay-paired",
            Self::Residual { meeting: true, relay: true } => "relay-meeting",
            Self::Seal { meeting: false } => "seal-paired",
            Self::Seal { meeting: true } => "seal-meeting",
            Self::Shared { meeting: false, advance: false } => "memo-paired",
            Self::Shared { meeting: true, advance: false } => "memo-meeting",
            Self::Shared { meeting: false, advance: true } => "union-paired",
            Self::Shared { meeting: true, advance: true } => "union-meeting",
            Self::Deferred(Opening::Fence { reverse: false, degree: false }) => "fence-free-forward",
            Self::Deferred(Opening::Fence { reverse: true, degree: false }) => "fence-free-reverse",
            Self::Deferred(Opening::Fence { reverse: false, degree: true }) => "fence-degree-forward",
            Self::Deferred(Opening::Fence { reverse: true, degree: true }) => "fence-degree-reverse",
            // A factor-specific rule requested through the pair API only.
            Self::Hub => "hub",
            Self::Two => "two",
        }
    }
}

/// Row replay is orthogonal to the search schedule. The short names
/// keep the two original continuation controls available unchanged.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Layout { Plain, Suffix, Slot(SlotMode) }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum SlotMode {
    Direct, Bits, Linked, Negative, Minority, Prefix(SignRule),
    List { early: bool }, Bitmap { early: bool },
    Chunks { rule: WeightRule, retain: bool },
}

/// Stride changes placement alone. The remaining rules use weights
/// observed when saving each completed chunk's signs.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum WeightRule {
    Stride, Anchored, Priced, Certified,
    MaskPrice, MaskCertified, MaskPrefix, MaskBudget, MaskInterleave, MaskGroups, MaskEager,
}

/// Which side of the occurrence chains to mark. These rules never change
/// which pairs must be proved or which answer rows are accepted.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum SignRule { Exact, Twice, Guard }

impl Layout {
    /// Every named layout and the schedule's default must pass the
    /// graph, budget and rollback checks when a control is added.
    #[cfg(test)]
    pub(super) fn cases(mode: Mode) -> impl Iterator<Item = (Mode, Option<Self>)> {
        std::iter::once((mode, None))
            .chain(Self::CONTROLS.into_iter().map(move |(_, layout)| (mode, Some(layout))))
    }

    // The longer forms precede their prefixes.
    const CONTROLS: [(&'static str, Self); 26] = [
        ("plain", Self::Plain), ("suffix", Self::Suffix),
        ("slotbits", Self::Slot(SlotMode::Bits)), ("slot", Self::Slot(SlotMode::Direct)),
        ("linked-negative", Self::Slot(SlotMode::Negative)),
        ("linked", Self::Slot(SlotMode::Linked)),
        ("minority-stride", Self::Slot(SlotMode::Chunks { rule: WeightRule::Stride, retain: false })),
        ("minority-anchored", Self::Slot(SlotMode::Chunks { rule: WeightRule::Anchored, retain: false })),
        ("minority-priced", Self::Slot(SlotMode::Chunks { rule: WeightRule::Priced, retain: false })),
        ("minority-certified-retain", Self::Slot(SlotMode::Chunks { rule: WeightRule::Certified, retain: true })),
        ("minority-certified", Self::Slot(SlotMode::Chunks { rule: WeightRule::Certified, retain: false })),
        ("minority-mask-price", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskPrice, retain: false })),
        ("minority-mask-certified", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskCertified, retain: false })),
        ("minority-mask-prefix", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskPrefix, retain: false })),
        ("minority-mask-budget", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskBudget, retain: false })),
        ("minority-mask-interleave", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskInterleave, retain: false })),
        ("minority-mask-groups", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskGroups, retain: false })),
        ("minority-mask-eager", Self::Slot(SlotMode::Chunks { rule: WeightRule::MaskEager, retain: false })),
        ("minority-exact", Self::Slot(SlotMode::Prefix(SignRule::Exact))),
        ("minority-twice", Self::Slot(SlotMode::Prefix(SignRule::Twice))),
        ("minority-guard", Self::Slot(SlotMode::Prefix(SignRule::Guard))),
        ("minority-list-exact", Self::Slot(SlotMode::List { early: true })),
        ("minority-list", Self::Slot(SlotMode::List { early: false })),
        ("minority-bitmap-exact", Self::Slot(SlotMode::Bitmap { early: true })),
        ("minority-bitmap", Self::Slot(SlotMode::Bitmap { early: false })),
        ("minority", Self::Slot(SlotMode::Minority)),
    ];
}

pub(super) struct Config {
    pub(super) mode: Mode,
    pub(super) log: Option<PathBuf>,
    pub(super) trace: Option<PathBuf>,
    pub(super) replay: Option<Layout>,
}

impl Config {
    pub(super) fn new(mode: Mode) -> Self {
        Self { mode, log: None, trace: None, replay: None }
    }

    fn parse(name: &str) -> Option<Self> {
        if let Some(mode) = Mode::parse(name) { return Some(Self::new(mode)) }
        let (layout, tail) = Layout::CONTROLS.into_iter().find_map(|(label, layout)| {
            name.strip_prefix(label).map(|tail| (layout, tail))
        })?;
        let mode = match tail {
            "1" | "4" => Mode::Sink { wide: tail == "4", solo: true },
            _ => {
                let mode = Mode::parse(tail.strip_prefix('-')?)?;
                if !mode.staged() || matches!(mode, Mode::Sink { solo: true, .. }) { return None }
                mode
            }
        };
        Some(Self { replay: Some(layout), ..Self::new(mode) })
    }

    pub(super) fn name(&self, mode: Mode) -> std::borrow::Cow<'static, str> {
        let Some(replay) = self.replay else { return mode.name().into() };
        let (layout, _) = Layout::CONTROLS.into_iter().find(|&(_, layout)| replay == layout)
            .expect("every replay layout has a worker control");
        if let Mode::Sink { wide, solo: true } = mode {
            format!("{layout}{}", if wide { 4 } else { 1 }).into()
        } else {
            format!("{layout}-{}", mode.name()).into()
        }
    }
}

pub(super) fn config() -> Option<&'static Config> {
    static CFG: OnceLock<Option<Config>> = OnceLock::new();
    CFG.get_or_init(|| Some(Config {
        log: std::env::var_os("TL_CRJ_LOG").map(PathBuf::from),
        trace: std::env::var_os("TL_CRJ_TRACE").map(PathBuf::from),
        ..Config::parse(&std::env::var("TL_CRJ").ok()?)?
    })).as_ref()
}

#[cfg(test)]
#[test]
fn replay_controls_round_trip_only_staged_schedules() {
    for (prefix, layout) in Layout::CONTROLS {
        for (suffix, schedule) in [("1","solo1"), ("4","solo4"), ("-sink1","sink1"), ("-sink4","sink4"),
            ("-cover","cover"), ("-cover-reverse","cover-reverse"), ("-matched","matched"),
            ("-cycle-reserve1","cycle-reserve1"), ("-cycle-priced4","cycle-priced4"), ("-bid4-4","bid4-4")] {
            let name = format!("{prefix}{suffix}");
            let cfg = Config::parse(&name).unwrap();
            assert_eq!(cfg.name(cfg.mode), name);
            assert_eq!(cfg.mode, Mode::parse(schedule).unwrap());
            assert_eq!(cfg.replay, Some(layout));
        }
    }
    for invalid in ["plain", "plain2", "plain-auto", "suffix-plain1", "suffix-meeting", "plain-solo4", "minority-guard",
        "minority-exact-solo4", "minority-twice-meeting", "minority-guard-minority4",
        "minority-list", "minority-bitmap-exact", "minority-list-guard1", "minority-bitmap-exact-solo1",
        "minority-certified-retain", "linked-negative0", "minority-anchored-solo4", "minority-priced-meeting"] {
        assert!(Config::parse(invalid).is_none());
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Proof { Zero(bool), Equivalent(bool), Descent, Forward, Reverse, Meet, Hub, Exhaust, Seal, Relay }

impl Proof {
    pub(super) fn yes(self) -> bool { !matches!(self, Self::Zero(false) | Self::Equivalent(false) | Self::Descent | Self::Exhaust | Self::Seal) }
    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Zero(_) => "zero",
            Self::Equivalent(_) => "equivalent",
            Self::Descent => "descent",
            Self::Forward => "forward",
            Self::Reverse => "reverse",
            Self::Meet => "meet",
            Self::Hub => "hub",
            Self::Seal => "seal",
            Self::Relay => "relay",
            Self::Exhaust => "exhaust",
        }
    }
}

#[derive(Default)]
pub(super) struct Counts {
    pub(super) sources: usize,
    pub(super) targets: usize,
    pub(super) pairs: usize,
}
