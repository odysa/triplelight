//! The outer expression is a sum of bag-valued branches. A branch
//! consists of at most one witness edge followed by a terminal test.
//! Alternatives within a closure instead define one directed relation.
use super::{Links, Mode, P, TermId, oriented};

pub(super) type Link = (TermId, bool);
const BRANCHES: usize = 8;

#[derive(Clone, Copy)]
pub(super) enum Test {
    Edge(Link),
    Once,
    Star,
    Plus,
}

#[derive(Clone, Copy)]
struct Branch {
    prefix: Option<Link>,
    end: Test,
}

pub(super) struct Plan {
    branches: [Branch; BRANCHES],
    len: usize,
    steps: Option<Links>,
    visits: u8,
}

impl Plan {
    pub(super) fn compile(p: &P, reverse: bool, mode: Mode) -> Option<Self> {
        match oriented(p, reverse).0 {
            P::Alt(..) if mode != Mode::Tail => {}
            P::Star(_) | P::Plus(_) | P::Opt(_)
                if matches!(mode, Mode::Tail | Mode::Both | Mode::Compact) => {}
            _ => return None,
        }
        let mut plan = Self {
            branches: [Branch {
                prefix: None,
                end: Test::Once,
            }; BRANCHES],
            len: 0,
            steps: None,
            visits: 64,
        };
        plan.add(p, reverse, None)?;
        Some(plan)
    }

    fn add(&mut self, p: &P, reverse: bool, prefix: Option<Link>) -> Option<()> {
        self.visits = self.visits.checked_sub(1)?;
        let (p, reverse) = oriented(p, reverse);
        let end = match p {
            P::Alt(a, b) => {
                self.add(a, reverse, prefix)?;
                return self.add(b, reverse, prefix);
            }
            P::Seq(a, b) if prefix.is_none() => {
                let (first, tail) = if reverse { (b, a) } else { (a, b) };
                return self.prepend(first, reverse, tail, reverse);
            }
            P::Link(None) => return Some(()),
            P::Link(Some(id)) => Test::Edge((*id, reverse)),
            P::Star(q) | P::Plus(q) | P::Opt(q) => {
                let steps = Links::compile(q, reverse)?;
                // One support table per expression. Different directed
                // alphabets decline before the first physical read.
                if self.steps.is_some_and(|prior| prior.arms() != steps.arms()) {
                    return None;
                }
                self.steps = Some(steps);
                match p {
                    P::Star(_) => Test::Star,
                    P::Plus(_) => Test::Plus,
                    _ => Test::Once,
                }
            }
            _ => return None,
        };
        *self.branches.get_mut(self.len)? = Branch { prefix, end };
        self.len += 1;
        Some(())
    }

    // Distribute a one-step alternative without dropping equal arms.
    fn prepend(&mut self, p: &P, back: bool, tail: &P, rev: bool) -> Option<()> {
        self.visits = self.visits.checked_sub(1)?;
        let (p, back) = oriented(p, back);
        match p {
            P::Alt(a, b) => {
                self.prepend(a, back, tail, rev)?;
                self.prepend(b, back, tail, rev)
            }
            P::Link(Some(id)) => self.add(tail, rev, Some((*id, back))),
            P::Link(None) => Some(()),
            _ => None,
        }
    }

    pub(super) fn terms(&self) -> impl ExactSizeIterator<Item = (Option<Link>, Test)> + '_ {
        self.branches[..self.len].iter().map(|b| (b.prefix, b.end))
    }

    pub(super) fn closure(&self) -> Option<Links> {
        self.steps.filter(|_| {
            self.terms()
                .any(|(_, end)| matches!(end, Test::Star | Test::Plus))
        })
    }

    pub(super) fn steps(&self) -> Option<Links> {
        self.steps
    }

    pub(super) fn boolean(&self) -> bool {
        self.len == 1 && self.branches[0].prefix.is_none()
    }
}
