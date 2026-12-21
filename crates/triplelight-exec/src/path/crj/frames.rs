//! Physical access experiments. None may look ahead in a logical
//! adjacency stream. A proof must be identical to one from ordinary seeks.
use super::index::Layout;
use super::protocol::{Pair, Proof};
use crate::{
    model::TermId,
    storage::{FrameAccess, FrameWork, Probe},
};
use sha2::{Digest, Sha256};
use std::sync::OnceLock;

#[derive(Clone, Copy, Default, PartialEq, Eq)]
enum Policy {
    #[default]
    Off,
    Control,
    Advance,
    Direct,
    Range,
    Meeting,
    Packed,
    Carry,
}

#[derive(Clone, Copy, Default, PartialEq, Eq)]
enum Frontier {
    #[default]
    Hash,
    Ordered,
    Bracket,
    Both,
    Limited,
    Rank,
    Adaptive,
}

impl Frontier {
    fn name(self) -> &'static str {
        match self {
            Self::Hash => "hash",
            Self::Ordered => "ordered",
            Self::Bracket => "bracket",
            Self::Both => "both",
            Self::Limited => "limited",
            Self::Rank => "rank",
            Self::Adaptive => "adaptive",
        }
    }
}

fn selected() -> (Policy, bool, Frontier) {
    static MODE: OnceLock<(Policy, bool, Frontier)> = OnceLock::new();
    *MODE.get_or_init(|| {
        let policy = match std::env::var("TL_CRJ_FRAME").as_deref() {
            Ok("control") => Policy::Control,
            Ok("advance") => Policy::Advance,
            Ok("direct") => Policy::Direct,
            Ok("range") => Policy::Range,
            Ok("meeting") => Policy::Meeting,
            Ok("packed") => Policy::Packed,
            Ok("carry") => Policy::Carry,
            _ => Policy::Off,
        };
        let options = if matches!(policy, Policy::Meeting | Policy::Carry) {
            match std::env::var("TL_CRJ_FRONTIER").as_deref() {
                Ok("ordered") => Frontier::Ordered,
                Ok("bracket") => Frontier::Bracket,
                Ok("both") => Frontier::Both,
                Ok("limited") => Frontier::Limited,
                Ok("rank") => Frontier::Rank,
                Ok("adaptive") => Frontier::Adaptive,
                _ => Frontier::Hash,
            }
        } else {
            Frontier::Hash
        };
        (
            policy,
            std::env::var_os("TL_CRJ_FRAME_ORDER").is_some(),
            options,
        )
    })
}

pub(super) fn layout() -> Layout {
    match selected().2 {
        Frontier::Ordered | Frontier::Both | Frontier::Rank => Layout::Ordered,
        Frontier::Limited | Frontier::Adaptive => Layout::Limited,
        _ => Layout::Hash,
    }
}

pub(super) fn compressed() -> Option<FrameAccess> {
    match selected().0 {
        Policy::Packed => Some(FrameAccess::Predicate),
        Policy::Carry => Some(FrameAccess::Continuation),
        _ => None,
    }
}

#[derive(Default)]
pub(super) struct Trial {
    policy: Policy,
    frontier: Frontier,
    bracket: [u64; 2],
    rank: [u64; 3],
    residency: [u64; 4],
    resumes: u64,
    advances: u64,
    ends: u64,
    direct: u64,
    questions: u64,
    bounds: u64,
    members: u64,
    // The combined record commits to every explicit pivot and decision.
    // The second stream isolates actual traversal from prepaid answers.
    order: Option<[Sha256; 2]>,
    lane: FrameWork,
}

impl Trial {
    pub(super) fn new(log: bool) -> Self {
        let (policy, verify, frontier) = selected();
        Self {
            policy,
            frontier,
            order: (log && verify && policy != Policy::Off).then(Default::default),
            ..Self::default()
        }
    }

    pub(super) fn next(
        &mut self,
        probe: &mut dyn Probe,
        prefix: &[TermId; 2],
        last: TermId,
    ) -> Option<Option<TermId>> {
        if last.0 == 0
            || !matches!(
                self.policy,
                Policy::Advance | Policy::Meeting | Policy::Packed | Policy::Carry
            )
        {
            return None;
        }
        self.resumes += 1;
        let next = probe.next_in_frame(prefix, last)?;
        self.advances += 1;
        self.ends += u64::from(next.is_none());
        Some(next)
    }

    /// A pivot checked all old arrivals before starting another round.
    /// Only the new neighbor in each direction can prove a direct hit.
    pub(super) fn delta(&mut self, arrived: [Option<TermId>; 2]) -> Option<[Option<TermId>; 2]> {
        if !matches!(
            self.policy,
            Policy::Direct | Policy::Meeting | Policy::Packed | Policy::Carry
        ) {
            return None;
        }
        self.direct += 1;
        Some(arrived)
    }

    /// While the root's first posting is still open, the arrival set
    /// is exactly the prefix through last. Never inspect later values.
    pub(super) fn member(
        &mut self,
        probe: &dyn Probe,
        predicate: TermId,
        key: TermId,
        root_prefix: impl FnOnce() -> Option<(TermId, TermId)>,
        bracket: impl FnOnce() -> Option<bool>,
        rank: impl FnOnce() -> Option<bool>,
    ) -> Option<bool> {
        if !matches!(
            self.policy,
            Policy::Range | Policy::Meeting | Policy::Packed | Policy::Carry
        ) {
            return None;
        }
        let (root, last) = root_prefix()?;
        self.questions += 1;
        if key >= last {
            self.bounds += 1;
            return Some(key == last && last.0 != 0);
        }
        if matches!(
            self.frontier,
            Frontier::Bracket
                | Frontier::Both
                | Frontier::Limited
                | Frontier::Rank
                | Frontier::Adaptive
        ) && let Some(hit) = bracket()
        {
            self.bracket[usize::from(hit)] += 1;
            return Some(hit);
        }
        if matches!(self.frontier, Frontier::Rank | Frontier::Adaptive) {
            self.rank[0] += 1;
            if let Some(hit) = rank() {
                self.rank[1 + usize::from(hit)] += 1;
                return Some(hit);
            }
        }
        let result = probe.in_frame(&[predicate, root], key)?;
        self.members += 1;
        Some(result)
    }

    // Domain-separated fixed-width records. This verification pass hashes
    // even repeated demands and never retains a query or a graph ID.
    pub(super) fn demand(&mut self, pair: Pair) {
        if let Some([h, _]) = &mut self.order {
            h.update([0]);
            h.update(pair.0.0.to_le_bytes());
            h.update(pair.1.0.to_le_bytes());
        }
    }

    pub(super) fn event(
        &mut self,
        pair: Pair,
        round: u64,
        reverse: bool,
        k: u64,
        y: Option<TermId>,
        exhausted: bool,
    ) {
        if let Some([h, paid]) = &mut self.order {
            paid.update([3, u8::from(reverse), u8::from(exhausted)]);
            paid.update(pair.0.0.to_le_bytes());
            paid.update(pair.1.0.to_le_bytes());
            paid.update(round.to_le_bytes());
            paid.update(k.to_le_bytes());
            paid.update(y.map_or(0, |id| id.0).to_le_bytes());
            h.update([1, u8::from(reverse), u8::from(exhausted)]);
            h.update(round.to_le_bytes());
            h.update(k.to_le_bytes());
            h.update(y.map_or(0, |id| id.0).to_le_bytes());
        }
    }

    pub(super) fn verdict(&mut self, proof: Proof) {
        if let Some([h, _]) = &mut self.order {
            h.update([2, u8::from(proof.yes()), proof.name().len() as u8]);
            h.update(proof.name().as_bytes());
        }
    }

    pub(super) fn residency(&mut self, counters: [u64; 4]) {
        for (sum, value) in self.residency.iter_mut().zip(counters) {
            *sum += value
        }
    }

    pub(super) fn lane_work(&mut self, work: FrameWork) {
        self.lane.reads += work.reads;
        self.lane.seeks += work.seeks;
        self.lane.advances += work.advances;
        self.lane.members += work.members;
    }

    pub(super) fn report(&self, out: &mut String) {
        use std::fmt::Write;
        if self.policy == Policy::Off {
            return;
        }
        write!(out, ",\"frame_resumes\":{},\"frame_advances\":{},\"frame_ends\":{},\"direct_rounds\":{},\"root_questions\":{},\"root_bounds\":{},\"root_members\":{}",
               self.resumes, self.advances, self.ends, self.direct, self.questions, self.bounds, self.members).unwrap();
        let [sorted, hashed, slots, capacity] = self.residency;
        let [misses, hits] = self.bracket;
        write!(out, ",\"frontier\":\"{}\",\"frontier_sorted\":{sorted},\"frontier_hashed\":{hashed},\"frontier_slots\":{slots},\"frontier_capacity\":{capacity},\"bracket_misses\":{misses},\"bracket_hits\":{hits}",self.frontier.name()).unwrap();
        if matches!(self.frontier, Frontier::Rank | Frontier::Adaptive) {
            let [checks, misses, hits] = self.rank;
            write!(
                out,
                ",\"rank_checks\":{checks},\"rank_hits\":{hits},\"rank_misses\":{misses}"
            )
            .unwrap();
        }
        if matches!(self.policy, Policy::Packed | Policy::Carry) {
            let lane = self.lane;
            write!(
                out,
                ",\"lane_reads\":{},\"lane_seeks\":{},\"lane_advances\":{},\"lane_members\":{}",
                lane.reads, lane.seeks, lane.advances, lane.members
            )
            .unwrap();
        }
        if let Some([order, paid]) = &self.order {
            for (name, hash) in [("demand", order), ("paid", paid)] {
                write!(out, r#","{name}_sha256":""#).unwrap();
                for byte in hash.clone().finalize() {
                    write!(out, "{byte:02x}").unwrap();
                }
                out.push('"');
            }
        }
    }
}
