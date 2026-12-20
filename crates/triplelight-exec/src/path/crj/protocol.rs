//! Experiment controls and the wire vocabulary shared by the scheduler
//! and its private, opt-in diagnostics. Nothing here identifies a query.
use std::{path::PathBuf, sync::OnceLock};
use crate::model::TermId;

pub(super) type Pair = (TermId, TermId);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Opening {
    Forward, Reverse, Reuse, Degree, Direct,
    Fence { reverse: bool, degree: bool },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Mode {
    Observe, Forward, Reverse, Heuristic, Independent, Paired, Meeting, Auto, Hub, Two, Deferred(Opening),
}

impl Mode {
    fn parse(name: &str) -> Option<Self> {
        Some(match name {
            "observe" => Self::Observe,
            "forward" => Self::Forward,
            "reverse" => Self::Reverse,
            "heuristic" => Self::Heuristic,
            "independent" => Self::Independent,
            "paired" => Self::Paired,
            "meeting" => Self::Meeting,
            "auto" => Self::Auto,
            "defer-forward" => Self::Deferred(Opening::Forward),
            "defer-reverse" => Self::Deferred(Opening::Reverse),
            "defer-reuse" => Self::Deferred(Opening::Reuse),
            "defer-degree" => Self::Deferred(Opening::Degree),
            "defer-direct" => Self::Deferred(Opening::Direct),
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
            Self::Forward => "forward",
            Self::Reverse => "reverse",
            Self::Heuristic => "heuristic",
            Self::Independent => "independent",
            Self::Paired => "paired",
            Self::Meeting => "meeting",
            Self::Auto => "auto",
            Self::Deferred(Opening::Forward) => "defer-forward",
            Self::Deferred(Opening::Reverse) => "defer-reverse",
            Self::Deferred(Opening::Reuse) => "defer-reuse",
            Self::Deferred(Opening::Degree) => "defer-degree",
            Self::Deferred(Opening::Direct) => "defer-direct",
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

pub(super) struct Config {
    pub(super) mode: Mode,
    pub(super) log: Option<PathBuf>,
    pub(super) trace: Option<PathBuf>,
}

pub(super) fn config() -> Option<&'static Config> {
    static CFG: OnceLock<Option<Config>> = OnceLock::new();
    CFG.get_or_init(|| Some(Config {
        mode: Mode::parse(&std::env::var("TL_CRJ").ok()?)?,
        log: std::env::var_os("TL_CRJ_LOG").map(PathBuf::from),
        trace: std::env::var_os("TL_CRJ_TRACE").map(PathBuf::from),
    })).as_ref()
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Proof { Zero(bool), Forward, Reverse, Meet, Hub, Exhaust }

impl Proof {
    pub(super) fn yes(self) -> bool { !matches!(self, Self::Zero(false) | Self::Exhaust) }
    pub(super) fn name(self) -> &'static str {
        match self {
            Self::Zero(_) => "zero",
            Self::Forward => "forward",
            Self::Reverse => "reverse",
            Self::Meet => "meet",
            Self::Hub => "hub",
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
