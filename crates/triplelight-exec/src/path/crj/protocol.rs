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

/// Additional non-origin discoveries retained and checked per fringe search.
pub(super) const FRINGE_K: usize = 8;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Race {
    Solo,
    Paired,
    Meeting,
    Watermark { meeting: bool },
    Balance { meeting: bool },
    CeilingMeeting,
    OnlineMeeting,
    PostingMeeting,
    Composite { meeting: bool, price: Ratio },
    Rebate { meeting: bool, price: Ratio },
    OppositeTie { meeting: bool, price: Ratio },
    Harmonic { meeting: bool },
}

pub(super) const SERVICE_TICKS: u32 = 1 << 16;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Calibration { Linear, Endpoint, Subadditive }

/// The last charged copy under the experimental common price.
/// Capping that price never caps the number of live search roots.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Plateau { All, Four, Two }

impl Plateau {
    pub(super) fn width(self, roots: u32) -> u32 {
        match self {
            Self::All => roots,
            Self::Four => roots.min(4),
            Self::Two => roots.min(2),
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Mode {
    Concave { meeting: bool },
    Plateau { meeting: bool, cutoff: Plateau },
    Calibrated { meeting: bool, rule: Calibration },
    Cycle { wide: bool, rule: Cycle },
    Bid { wide: bool, tariff: Tariff },
    Sink { wide: bool, solo: bool }, Spokes { wide: bool, contacts: Contacts }, Assist(Assistance), Frontier, WideFrontier, Cited, WideCited,
    Observe, ObserveOrder, Forward, Reverse, Heuristic, Independent, Paired, Meeting, Auto, Hub, Two, Deferred(Opening),
    Cover { reverse: bool }, Matched,
    Partial { reverse: bool },
    Union { reverse: bool },
    Rolling { reverse: bool, schedule: Race },
    Fringe { reverse: bool },
    Seal { meeting: bool },
    Residual { meeting: bool, relay: bool },
    Arena { meeting: bool, seal: bool },
    Weighted { meeting: bool, price: Price },
    Shared { meeting: bool, advance: bool },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Ratio { Quarter, Equal, Double }

impl Ratio {
    pub(super) fn parts(self) -> (i64,i64) {
        match self {
            Self::Quarter => (1,4),
            Self::Equal => (1,1),
            Self::Double => (2,1),
        }
    }
}

impl Mode {
    pub(super) fn composite(self) -> Option<Ratio> {
        match self {
            Self::Rolling { schedule: Race::Composite { price, .. } | Race::Rebate { price, .. } | Race::OppositeTie { price, .. }, .. } => Some(price),
            _ => None,
        }
    }

    pub(super) fn rebates(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::Rebate { .. } | Race::OppositeTie { .. }, .. })
    }

    pub(super) fn opposite_ties(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::OppositeTie { .. }, .. })
    }

    pub(super) fn watermarked(self) -> bool {
        self.rolling_census() || self.online_ceiling() || self.composite().is_some()
            || self.harmonic()
            || matches!(self, Self::Rolling { schedule: Race::Watermark { .. }, .. })
    }

    pub(super) fn harmonic(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::Harmonic { .. }, .. })
    }

    pub(super) fn balanced(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::Balance { .. }, .. })
    }

    pub(super) fn ceiling(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::CeilingMeeting, .. })
    }

    pub(super) fn online_ceiling(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::OnlineMeeting | Race::PostingMeeting, .. })
    }

    pub(super) fn posting_meeting(self) -> bool {
        matches!(self, Self::Rolling { schedule: Race::PostingMeeting, .. })
    }

    pub(super) fn rolling_census(self) -> bool { self.balanced() || self.ceiling() }

    /// A fixed cap requires all distinct endpoints before the first bid.
    pub(super) fn needs_census(self) -> bool {
        self.rolling_census() || self.has_ledger()
    }

    pub(super) fn has_ledger(self) -> bool {
        matches!(self, Self::Calibrated { .. } | Self::Concave { .. } | Self::Plateau { .. })
    }

    /// All certificate policies require one fixed opposite role.
    pub(super) fn certificate_direction(self) -> Option<bool> {
        match self {
            Self::Partial { reverse } | Self::Rolling { reverse, .. } | Self::Union { reverse } | Self::Fringe { reverse } => Some(reverse),
            _ => None,
        }
    }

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
            "concave-paired" => Self::Concave { meeting: false },
            "concave-meeting" => Self::Concave { meeting: true },
            "saturated-paired" => Self::Plateau { meeting: false, cutoff: Plateau::All },
            "saturated-meeting" => Self::Plateau { meeting: true, cutoff: Plateau::All },
            "plateau4-paired" => Self::Plateau { meeting: false, cutoff: Plateau::Four },
            "plateau4-meeting" => Self::Plateau { meeting: true, cutoff: Plateau::Four },
            "plateau2-paired" => Self::Plateau { meeting: false, cutoff: Plateau::Two },
            "plateau2-meeting" => Self::Plateau { meeting: true, cutoff: Plateau::Two },
            "calibrated-paired" => Self::Calibrated { meeting: false, rule: Calibration::Subadditive },
            "calibrated-meeting" => Self::Calibrated { meeting: true, rule: Calibration::Subadditive },
            "endpoint-paired" => Self::Calibrated { meeting: false, rule: Calibration::Endpoint },
            "endpoint-meeting" => Self::Calibrated { meeting: true, rule: Calibration::Endpoint },
            "calibrated0-paired" => Self::Calibrated { meeting: false, rule: Calibration::Linear },
            "calibrated0-meeting" => Self::Calibrated { meeting: true, rule: Calibration::Linear },
            "observe" => Self::Observe,
            "observe-order" => Self::ObserveOrder,
            "forward" => Self::Forward,
            "reverse" => Self::Reverse,
            "partial-forward" => Self::Partial { reverse: false },
            "partial-reverse" => Self::Partial { reverse: true },
            "union-rolling-forward" => Self::Rolling { reverse: false, schedule: Race::Solo },
            "union-rolling-reverse" => Self::Rolling { reverse: true, schedule: Race::Solo },
            "union-paired-forward" => Self::Rolling { reverse: false, schedule: Race::Paired },
            "union-paired-reverse" => Self::Rolling { reverse: true, schedule: Race::Paired },
            "union-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Meeting },
            "union-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Meeting },
            "union-watermark-forward" => Self::Rolling { reverse: false, schedule: Race::Watermark { meeting: false } },
            "union-watermark-reverse" => Self::Rolling { reverse: true, schedule: Race::Watermark { meeting: false } },
            "union-watermark-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Watermark { meeting: true } },
            "union-watermark-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Watermark { meeting: true } },
            "union-harmonic-forward" => Self::Rolling { reverse: false, schedule: Race::Harmonic { meeting: false } },
            "union-harmonic-reverse" => Self::Rolling { reverse: true, schedule: Race::Harmonic { meeting: false } },
            "union-harmonic-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Harmonic { meeting: true } },
            "union-harmonic-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Harmonic { meeting: true } },
            "union-balance-forward" => Self::Rolling { reverse: false, schedule: Race::Balance { meeting: false } },
            "union-balance-reverse" => Self::Rolling { reverse: true, schedule: Race::Balance { meeting: false } },
            "union-balance-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Balance { meeting: true } },
            "union-balance-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Balance { meeting: true } },
            "union-ceiling-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::CeilingMeeting },
            "union-ceiling-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::CeilingMeeting },
            "union-online-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::OnlineMeeting },
            "union-online-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::OnlineMeeting },
            "union-posting-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::PostingMeeting },
            "union-posting-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::PostingMeeting },
            "union-composite-quarter-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Quarter } },
            "union-composite-quarter-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Quarter } },
            "union-composite-quarter-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Quarter } },
            "union-composite-quarter-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Quarter } },
            "union-composite-equal-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Equal } },
            "union-composite-equal-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Equal } },
            "union-composite-equal-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Equal } },
            "union-composite-equal-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Equal } },
            "union-composite-double-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Double } },
            "union-composite-double-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Double } },
            "union-composite-double-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Double } },
            "union-composite-double-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Double } },
            "union-rebate-quarter-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Quarter } },
            "union-rebate-quarter-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Quarter } },
            "union-rebate-quarter-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Quarter } },
            "union-rebate-quarter-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Quarter } },
            "union-rebate-equal-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Equal } },
            "union-rebate-equal-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Equal } },
            "union-rebate-equal-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Equal } },
            "union-rebate-equal-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Equal } },
            "union-rebate-double-direct-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Double } },
            "union-rebate-double-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Double } },
            "union-rebate-double-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Double } },
            "union-rebate-double-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Double } },
            "union-opposite-quarter-direct-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Quarter } },
            "union-opposite-quarter-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Quarter } },
            "union-opposite-quarter-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Quarter } },
            "union-opposite-quarter-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Quarter } },
            "union-opposite-equal-direct-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Equal } },
            "union-opposite-equal-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Equal } },
            "union-opposite-equal-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Equal } },
            "union-opposite-equal-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Equal } },
            "union-opposite-double-direct-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Double } },
            "union-opposite-double-meeting-forward" => Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Double } },
            "union-opposite-double-direct-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Double } },
            "union-opposite-double-meeting-reverse" => Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Double } },
            "union-forward" => Self::Union { reverse: false },
            "union-reverse" => Self::Union { reverse: true },
            "fringe-forward" => Self::Fringe { reverse: false },
            "fringe-reverse" => Self::Fringe { reverse: true },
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
            Self::Concave { meeting: false } => "concave-paired",
            Self::Concave { meeting: true } => "concave-meeting",
            Self::Plateau { meeting: false, cutoff: Plateau::All } => "saturated-paired",
            Self::Plateau { meeting: true, cutoff: Plateau::All } => "saturated-meeting",
            Self::Plateau { meeting: false, cutoff: Plateau::Four } => "plateau4-paired",
            Self::Plateau { meeting: true, cutoff: Plateau::Four } => "plateau4-meeting",
            Self::Plateau { meeting: false, cutoff: Plateau::Two } => "plateau2-paired",
            Self::Plateau { meeting: true, cutoff: Plateau::Two } => "plateau2-meeting",
            Self::Calibrated { meeting: false, rule: Calibration::Subadditive } => "calibrated-paired",
            Self::Calibrated { meeting: true, rule: Calibration::Subadditive } => "calibrated-meeting",
            Self::Calibrated { meeting: false, rule: Calibration::Endpoint } => "endpoint-paired",
            Self::Calibrated { meeting: true, rule: Calibration::Endpoint } => "endpoint-meeting",
            Self::Calibrated { meeting: false, rule: Calibration::Linear } => "calibrated0-paired",
            Self::Calibrated { meeting: true, rule: Calibration::Linear } => "calibrated0-meeting",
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
            Self::Partial { reverse: false } => "partial-forward",
            Self::Partial { reverse: true } => "partial-reverse",
            Self::Rolling { reverse: false, schedule: Race::Solo } => "union-rolling-forward",
            Self::Rolling { reverse: true, schedule: Race::Solo } => "union-rolling-reverse",
            Self::Rolling { reverse: false, schedule: Race::Paired } => "union-paired-forward",
            Self::Rolling { reverse: true, schedule: Race::Paired } => "union-paired-reverse",
            Self::Rolling { reverse: false, schedule: Race::Meeting } => "union-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Meeting } => "union-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Watermark { meeting: false } } => "union-watermark-forward",
            Self::Rolling { reverse: true, schedule: Race::Watermark { meeting: false } } => "union-watermark-reverse",
            Self::Rolling { reverse: false, schedule: Race::Watermark { meeting: true } } => "union-watermark-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Watermark { meeting: true } } => "union-watermark-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Harmonic { meeting: false } } => "union-harmonic-forward",
            Self::Rolling { reverse: true, schedule: Race::Harmonic { meeting: false } } => "union-harmonic-reverse",
            Self::Rolling { reverse: false, schedule: Race::Harmonic { meeting: true } } => "union-harmonic-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Harmonic { meeting: true } } => "union-harmonic-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Balance { meeting: false } } => "union-balance-forward",
            Self::Rolling { reverse: true, schedule: Race::Balance { meeting: false } } => "union-balance-reverse",
            Self::Rolling { reverse: false, schedule: Race::Balance { meeting: true } } => "union-balance-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Balance { meeting: true } } => "union-balance-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::CeilingMeeting } => "union-ceiling-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::CeilingMeeting } => "union-ceiling-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::OnlineMeeting } => "union-online-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::OnlineMeeting } => "union-online-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::PostingMeeting } => "union-posting-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::PostingMeeting } => "union-posting-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Quarter } } => "union-composite-quarter-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Quarter } } => "union-composite-quarter-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Quarter } } => "union-composite-quarter-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Quarter } } => "union-composite-quarter-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Equal } } => "union-composite-equal-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Equal } } => "union-composite-equal-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Equal } } => "union-composite-equal-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Equal } } => "union-composite-equal-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: false, price: Ratio::Double } } => "union-composite-double-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Composite { meeting: true, price: Ratio::Double } } => "union-composite-double-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: false, price: Ratio::Double } } => "union-composite-double-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Composite { meeting: true, price: Ratio::Double } } => "union-composite-double-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Quarter } } => "union-rebate-quarter-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Quarter } } => "union-rebate-quarter-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Quarter } } => "union-rebate-quarter-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Quarter } } => "union-rebate-quarter-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Equal } } => "union-rebate-equal-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Equal } } => "union-rebate-equal-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Equal } } => "union-rebate-equal-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Equal } } => "union-rebate-equal-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: false, price: Ratio::Double } } => "union-rebate-double-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::Rebate { meeting: true, price: Ratio::Double } } => "union-rebate-double-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: false, price: Ratio::Double } } => "union-rebate-double-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::Rebate { meeting: true, price: Ratio::Double } } => "union-rebate-double-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Quarter } } => "union-opposite-quarter-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Quarter } } => "union-opposite-quarter-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Quarter } } => "union-opposite-quarter-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Quarter } } => "union-opposite-quarter-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Equal } } => "union-opposite-equal-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Equal } } => "union-opposite-equal-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Equal } } => "union-opposite-equal-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Equal } } => "union-opposite-equal-meeting-reverse",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: false, price: Ratio::Double } } => "union-opposite-double-direct-forward",
            Self::Rolling { reverse: false, schedule: Race::OppositeTie { meeting: true, price: Ratio::Double } } => "union-opposite-double-meeting-forward",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: false, price: Ratio::Double } } => "union-opposite-double-direct-reverse",
            Self::Rolling { reverse: true, schedule: Race::OppositeTie { meeting: true, price: Ratio::Double } } => "union-opposite-double-meeting-reverse",
            Self::Union { reverse: false } => "union-forward",
            Self::Union { reverse: true } => "union-reverse",
            Self::Fringe { reverse: false } => "fringe-forward",
            Self::Fringe { reverse: true } => "fringe-reverse",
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
fn calibration_requires_complete_rows_and_an_explicit_proof_rule() {
    for (name, mode) in [
        ("concave-paired", Mode::Concave { meeting: false }),
        ("concave-meeting", Mode::Concave { meeting: true }),
        ("saturated-paired", Mode::Plateau { meeting: false, cutoff: Plateau::All }),
        ("saturated-meeting", Mode::Plateau { meeting: true, cutoff: Plateau::All }),
        ("plateau4-paired", Mode::Plateau { meeting: false, cutoff: Plateau::Four }),
        ("plateau4-meeting", Mode::Plateau { meeting: true, cutoff: Plateau::Four }),
        ("plateau2-paired", Mode::Plateau { meeting: false, cutoff: Plateau::Two }),
        ("plateau2-meeting", Mode::Plateau { meeting: true, cutoff: Plateau::Two }),
        ("calibrated-paired", Mode::Calibrated { meeting: false, rule: Calibration::Subadditive }),
        ("calibrated-meeting", Mode::Calibrated { meeting: true, rule: Calibration::Subadditive }),
        ("endpoint-paired", Mode::Calibrated { meeting: false, rule: Calibration::Endpoint }),
        ("endpoint-meeting", Mode::Calibrated { meeting: true, rule: Calibration::Endpoint }),
        ("calibrated0-paired", Mode::Calibrated { meeting: false, rule: Calibration::Linear }),
        ("calibrated0-meeting", Mode::Calibrated { meeting: true, rule: Calibration::Linear }),
    ] {
        let cfg = Config::parse(name).unwrap();
        assert_eq!(cfg.mode, mode);
        assert_eq!(cfg.name(mode), name);
        assert!(mode.needs_census());
        assert!(mode.certificate_direction().is_none());
        assert!(!mode.watermarked() && !mode.staged());
        assert!(Config::parse(&format!("slot-{name}")).is_none());
    }
    for name in ["calibrated", "endpoint", "calibrated0", "calibrated-auto", "concave", "concave-auto",
        "saturated", "saturated-auto", "plateau1-paired", "plateau3-meeting", "plateau4"] {
        assert!(Config::parse(name).is_none());
    }
}

#[cfg(test)]
#[test]
fn posting_meeting_is_a_distinct_online_only_control() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        let name = format!("union-posting-meeting-{side}");
        let cfg = Config::parse(&name).unwrap();
        assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::PostingMeeting });
        assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
        assert!(cfg.mode.posting_meeting() && cfg.mode.online_ceiling() && cfg.mode.watermarked());
        assert!(!cfg.mode.rolling_census() && !cfg.mode.staged());
        assert_eq!(cfg.name(cfg.mode), name);
        assert!(Config::parse(&format!("union-posting-{side}")).is_none());
        assert!(Config::parse(&format!("plain-{name}")).is_none());
    }
    assert!(Config::parse("union-posting-meeting").is_none());
}

#[cfg(test)]
#[test]
fn online_clock_never_enters_a_census_or_indexed_layout() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        let name = format!("union-online-meeting-{side}");
        let cfg = Config::parse(&name).unwrap();
        assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::OnlineMeeting });
        assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
        assert!(cfg.mode.online_ceiling() && cfg.mode.watermarked());
        assert!(!cfg.mode.rolling_census() && !cfg.mode.staged());
        assert_eq!(cfg.name(cfg.mode), name);
        assert!(Config::parse(&format!("union-online-{side}")).is_none());
        assert!(Config::parse(&format!("plain-{name}")).is_none());
    }
    assert!(Config::parse("union-online-meeting").is_none());
}

#[cfg(test)]
#[test]
fn ceiling_requires_meetings_and_an_explicit_materialized_direction() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        let name = format!("union-ceiling-meeting-{side}");
        let cfg = Config::parse(&name).unwrap();
        assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::CeilingMeeting });
        assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
        assert!(cfg.mode.ceiling() && cfg.mode.rolling_census() && cfg.mode.watermarked());
        assert!(!cfg.mode.balanced() && !cfg.mode.staged());
        assert_eq!(cfg.name(cfg.mode), name);
        assert!(Config::parse(&format!("union-ceiling-{side}")).is_none());
        assert!(Config::parse(&format!("plain-{name}")).is_none());
    }
    assert!(Config::parse("union-ceiling-meeting").is_none());
}

#[cfg(test)]
#[test]
fn balance_is_explicit_and_materialized_only() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        for (suffix, meeting) in [("", false), ("-meeting", true)] {
            let name = format!("union-balance{suffix}-{side}");
            let cfg = Config::parse(&name).unwrap();
            assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::Balance { meeting } });
            assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
            assert!(cfg.mode.balanced() && cfg.mode.watermarked());
            assert_eq!(cfg.name(cfg.mode), name);
            assert!(Config::parse(&format!("plain-{name}")).is_none());
        }
    }
    assert!(Config::parse("union-balance").is_none());
    assert!(Config::parse("union-balance-meeting").is_none());
}

#[cfg(test)]
#[test]
fn watermark_requires_an_explicit_rolling_direction() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        for (suffix, meeting) in [("", false), ("-meeting", true)] {
            let name = format!("union-watermark{suffix}-{side}");
            let cfg = Config::parse(&name).unwrap();
            assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::Watermark { meeting } });
            assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
            assert!(cfg.mode.watermarked());
            assert_eq!(cfg.name(cfg.mode), name);
            assert!(Config::parse(&format!("plain-{name}")).is_none());
        }
    }
    assert!(Config::parse("union-watermark").is_none());
    assert!(Config::parse("union-watermark-meeting").is_none());
}

#[cfg(test)]
#[test]
fn harmonic_modes_require_an_explicit_direction() {
    for (side, reverse) in [("forward", false), ("reverse", true)] {
        for (suffix, meeting) in [("", false), ("-meeting", true)] {
            let name = format!("union-harmonic{suffix}-{side}");
            let cfg = Config::parse(&name).unwrap();
            assert_eq!(cfg.mode, Mode::Rolling { reverse, schedule: Race::Harmonic { meeting } });
            assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
            assert!(cfg.mode.harmonic() && cfg.mode.watermarked());
            assert!(!cfg.mode.rolling_census() && !cfg.mode.online_ceiling() && !cfg.mode.staged());
            assert!(cfg.replay.is_none());
            assert_eq!(cfg.name(cfg.mode), name);
            assert!(Config::parse(&format!("plain-{name}")).is_none());
        }
    }
    assert!(Config::parse("union-harmonic").is_none());
    assert!(Config::parse("union-harmonic-meeting").is_none());
}

#[cfg(test)]
#[test]
fn fringe_requires_explicit_direction_and_a_single_goal() {
    for (name, reverse) in [("fringe-forward", false), ("fringe-reverse", true)] {
        let cfg = Config::parse(name).unwrap();
        assert_eq!(cfg.name(cfg.mode), name);
        assert_eq!(cfg.mode.certificate_direction(), Some(reverse));
        assert_eq!(cfg.replay, None);
        assert!(Config::parse(&format!("plain-{name}")).is_none());
    }
    assert!(Config::parse("fringe").is_none());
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

#[cfg(test)]
#[test]
fn composite_prices_require_direction_and_evidence() {
    for price in ["quarter","equal","double"] {
        for evidence in ["meeting","direct"] {
            for side in ["forward","reverse"] {
                let name = format!("union-composite-{price}-{evidence}-{side}");
                let cfg = Config::parse(&name).unwrap();
                assert!(cfg.mode.composite().is_some() && cfg.mode.watermarked());
                assert!(!cfg.mode.rolling_census() && !cfg.mode.staged() && !cfg.mode.online_ceiling());
                assert_eq!(cfg.mode.certificate_direction(), Some(side == "reverse"));
                assert_eq!(cfg.name(cfg.mode), name);
            }
        }
    }
    assert!(Config::parse("union-composite-equal-forward").is_none());
}
