//! Residual index for an incomplete contact certificate. The index
//! freezes the original first arrivals, never a moving traversal label.
//! Columns of one label may occupy many disjoint runs. Keep their
//! order by linking either individual ordinals or contiguous ranges.
use super::{END, Space, TermId, UNBOUND};
use std::ops::RangeInclusive;

struct Run {
    start: u32,
    end: u32,
    next: u32,
}

enum Members {
    Runs(Vec<Run>),
    Columns(Vec<u32>),
}

impl Members {
    fn append(&mut self, i: u32, repeated: bool) -> u32 {
        match self {
            Self::Columns(_) => i,
            Self::Runs(spans) => {
                if repeated {
                    spans.last_mut().expect("previous nonempty column").end = i;
                } else {
                    spans.push(Run {
                        start: i,
                        end: i,
                        next: END,
                    });
                }
                (spans.len() - 1) as u32
            }
        }
    }

    fn link(&mut self, tail: u32, member: u32) {
        match self {
            Self::Runs(spans) => spans[tail as usize].next = member,
            Self::Columns(next) => next[tail as usize] = member,
        }
    }

    fn segment(&self, member: u32) -> (RangeInclusive<u32>, u32) {
        match self {
            Self::Runs(spans) => {
                let span = &spans[member as usize];
                (span.start..=span.end, span.next)
            }
            Self::Columns(next) => (member..=member, next[member as usize]),
        }
    }
}

struct Group {
    label: TermId,
    head: u32,
    tail: u32,
    mass: u64,
}

impl Group {
    fn start(label: TermId, member: u32, mass: u64) -> Self {
        Self {
            label,
            head: member,
            tail: member,
            mass,
        }
    }

    fn append(&mut self, member: u32, mass: u64, members: &mut Members) -> Option<()> {
        self.mass = self.mass.checked_add(mass)?;
        if self.tail != member {
            members.link(self.tail, member);
            self.tail = member;
        }
        Some(())
    }

    fn credit(
        &self,
        s: TermId,
        f: TermId,
        members: &Members,
        visit: &mut impl FnMut(usize) -> Option<u64>,
    ) -> Option<u64> {
        if self.label == s || self.label == f {
            return Some(self.mass);
        }
        let mut total = 0u64;
        let mut member = self.head;
        while member != END {
            let (span, next) = members.segment(member);
            for j in span {
                total = total.checked_add(visit(j as usize)?)?;
            }
            member = next;
        }
        Some(total)
    }
}

pub(super) struct Index {
    groups: Vec<Group>,
    members: Members,
}

enum Encoding {
    Runs(usize),
    Columns(usize),
}

pub(super) struct Layout {
    labels: usize,
    encoding: Encoding,
}

impl Layout {
    /// The parent caps the combined number of endpoints at 2^24.
    /// A repeated label after an empty column begins a new run.
    pub(super) fn choose(first: &[TermId], labels: usize, space: &Space<'_>) -> Self {
        let mut runs = 0;
        for (i, &label) in first.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if label != UNBOUND && (i == 0 || first[i - 1] != label) {
                runs += 1;
            }
        }
        let encoding = if runs * size_of::<Run>() < first.len() * size_of::<u32>() {
            Encoding::Runs(runs)
        } else {
            Encoding::Columns(first.len())
        };
        Self { labels, encoding }
    }

    pub(super) fn charge(&self) -> u64 {
        let links = match self.encoding {
            Encoding::Runs(n) => n * size_of::<Run>(),
            Encoding::Columns(n) => n * size_of::<u32>(),
        };
        512 + (links + self.labels * size_of::<Group>()) as u64
    }

    /// The frequency table already knows each label's first-appearance
    /// ordinal. Keep only those records and the cheaper member encoding.
    pub(super) fn build(
        self,
        first: &[TermId],
        weights: &[u64],
        ordinal: impl Fn(TermId) -> Option<usize>,
        space: &Space<'_>,
    ) -> Option<Index> {
        let mut groups: Vec<Group> = Vec::new();
        groups.try_reserve_exact(self.labels).ok()?;
        let mut members = match self.encoding {
            Encoding::Runs(runs) => {
                let mut spans = Vec::new();
                spans.try_reserve_exact(runs).ok()?;
                Members::Runs(spans)
            }
            Encoding::Columns(columns) => {
                let mut next = Vec::new();
                next.try_reserve_exact(columns).ok()?;
                while next.len() < columns {
                    space.check();
                    next.resize((next.len() + 4096).min(columns), END);
                }
                Members::Columns(next)
            }
        };
        for (i, &label) in first.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            if label == UNBOUND {
                continue;
            }
            let member = members.append(i as u32, i > 0 && first[i - 1] == label);
            let k = ordinal(label)?;
            if k == groups.len() {
                groups.push(Group::start(label, member, weights[i]));
            } else {
                groups
                    .get_mut(k)?
                    .append(member, weights[i], &mut members)?;
            }
        }
        Some(Index { groups, members })
    }
}

impl Index {
    /// First-appearance group order and stable order within a group
    /// keep the exception stream independent of hash iteration order.
    pub(super) fn row(
        &self,
        s: TermId,
        first: TermId,
        mut visit: impl FnMut(usize) -> Option<u64>,
    ) -> Option<u64> {
        self.groups.iter().try_fold(0u64, |total, group| {
            total.checked_add(group.credit(s, first, &self.members, &mut visit)?)
        })
    }
}
