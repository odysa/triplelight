//! Residual index for an incomplete contact certificate. The index
//! freezes the original first arrivals, never a moving traversal label.
//! Columns of one label may occupy many disjoint runs. Keep their
//! order by linking either individual ordinals or contiguous ranges.
use super::{END, Shore, Space, TermId, UNBOUND};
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
    pub(super) fn linked(columns: usize, labels: usize) -> Self {
        Self {
            labels,
            encoding: Encoding::Columns(columns),
        }
    }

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
        weights: Shore<'_>,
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
                groups.push(Group::start(label, member, weights.weight(i)));
            } else {
                groups
                    .get_mut(k)?
                    .append(member, weights.weight(i), &mut members)?;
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

/// After a cursor exhausts, the scheduler may supply either the next
/// cell or the answer for this whole row, replacing earlier credits.
pub(super) enum Value {
    Cell(u64),
    Row(u64),
}

/// Only the retirement arm pays for mutable links. One sentinel at
/// the end of the group list points to the first active group.
pub(super) struct Active {
    groups: Vec<Group>,
    columns: Vec<u32>,
    labels: Vec<u32>,
}

impl Index {
    pub(super) fn activate(self, space: &Space<'_>) -> Option<Active> {
        let Members::Columns(columns) = self.members else {
            return None;
        };
        let mut labels = Vec::new();
        labels.try_reserve_exact(self.groups.len() + 1).ok()?;
        for i in 1..=self.groups.len() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            labels.push(i as u32);
        }
        labels.push(0);
        Some(Active {
            groups: self.groups,
            columns,
            labels,
        })
    }
}

impl Group {
    /// A closed column has no remaining contribution to this group.
    /// Its future positive contributions are already in the row ledger.
    fn residual(
        &mut self,
        next: &mut [u32],
        weights: Shore<'_>,
        sum: &mut u64,
        visit: &mut impl FnMut(usize) -> Option<(Value, bool)>,
    ) -> Option<bool> {
        let mut prior = END;
        let mut column = self.head;
        while column != END {
            let j = column as usize;
            let (value, closed) = visit(j)?;
            if closed {
                self.mass = self.mass.checked_sub(weights.weight(j))?;
                if prior == END {
                    self.head = next[j];
                } else {
                    next[prior as usize] = next[j];
                }
                if self.tail == column {
                    self.tail = prior;
                }
            } else {
                prior = column;
            }
            match value {
                Value::Cell(weight) => *sum = sum.checked_add(weight)?,
                Value::Row(weight) => {
                    *sum = weight;
                    return Some(true);
                }
            }
            column = next[j];
        }
        Some(false)
    }
}

impl Active {
    /// Reconstruct exactly the unretired suffix in stable bucket order.
    /// An erased column may already have credited a future row, so it
    /// must never be placed in the successor structure a second time.
    pub(super) fn remaining(
        &self,
        space: &Space<'_>,
        mut visit: impl FnMut(TermId, u32) -> Option<()>,
    ) -> Option<()> {
        let mut steps = 0usize;
        for (i, group) in self.groups.iter().enumerate() {
            if i.is_multiple_of(4096) {
                space.check()
            }
            let mut k = group.head;
            while k != END {
                if steps.is_multiple_of(4096) {
                    space.check()
                }
                visit(group.label, k)?;
                k = self.columns[k as usize];
                steps += 1;
            }
        }
        Some(())
    }

    pub(super) fn row(
        &mut self,
        s: TermId,
        first: TermId,
        weights: Shore<'_>,
        prepaid: u64,
        mut visit: impl FnMut(Option<(usize, usize)>) -> Option<(Value, bool)>,
    ) -> Option<u64> {
        let mut sum = prepaid;
        let mut prior = self.groups.len();
        while (self.labels[prior] as usize) < self.groups.len() {
            let i = self.labels[prior] as usize;
            let group = &mut self.groups[i];
            let closed = if group.label == s || group.label == first {
                sum = sum.checked_add(group.mass)?;
                false
            } else {
                group.residual(&mut self.columns, weights, &mut sum, &mut |j| {
                    visit(Some((i, j)))
                })?
            };
            if group.head == END {
                self.labels[prior] = self.labels[i];
            } else {
                prior = i;
            }
            if closed {
                return Some(sum);
            }
        }
        // Deferred keys after the last surviving member still belong
        // to this row. They can also settle the entire row by exhaustion.
        match visit(None)?.0 {
            Value::Cell(extra) => sum.checked_add(extra),
            Value::Row(exact) => Some(exact),
        }
    }
}
