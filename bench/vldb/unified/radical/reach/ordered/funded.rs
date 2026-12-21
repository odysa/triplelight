//! Cooperative reader of a single deterministic expansion stream.
//! At each suspension either the next column lookup has a known price,
//! one transition is available, or this head has been completed.
use super::{Budget, Exploration, Failure, Relation};
use crate::{contract::Work, radical::packed::Permit};
use std::{
    cell::Cell,
    future::{poll_fn, Future},
    mem::{size_of, size_of_val},
    ops::Range,
    pin::Pin,
    rc::Rc,
    task::{Context, Poll, Waker},
};

#[derive(Default)]
struct Channel {
    permit: Permit,
    command: Cell<Option<usize>>,
    ready: Cell<bool>,
    link: Cell<Option<(usize, u64)>>,
    probes: Cell<u64>,
    jumps: Cell<u64>,
}
impl Channel {
    async fn wait(&self) -> usize {
        poll_fn(|_| {
            if let Some(h) = self.command.take() {
                Poll::Ready(h)
            } else {
                self.ready.set(true);
                Poll::Pending
            }
        })
        .await
    }
    async fn emit(&self, head: usize, x: u64) {
        let mut waiting = false;
        poll_fn(|_| {
            if waiting {
                Poll::Ready(())
            } else {
                self.link.set(Some((head, x)));
                waiting = true;
                Poll::Pending
            }
        })
        .await
    }
    fn probe(&self) {
        self.probes.set(self.probes.get() + 1);
    }
    fn jump(&self, b: bool) {
        self.jumps.set(self.jumps.get() + u64::from(b));
    }
}

pub(super) struct Reader<'a> {
    channel: Rc<Channel>,
    machine: Pin<Box<dyn Future<Output = ()> + 'a>>,
}

impl<'a> Reader<'a> {
    pub fn new(
        db: &'a Relation,
        terms: Range<usize>,
        backward: bool,
        budget: &mut Budget,
    ) -> Result<Self, Failure> {
        budget.reserve(size_of::<Channel>() + 2 * size_of::<usize>())?;
        let channel = Rc::new(Channel::default());
        channel.ready.set(true);
        let stream = channel.clone();
        let machine = async move {
            loop {
                let h = stream.wait().await;
                if backward {
                    db.funded_reverse(h, &terms, &stream).await;
                } else {
                    db.funded_forward(h, &terms, &stream).await;
                }
            }
        };
        budget.reserve(size_of_val(&machine))?;
        Ok(Self {
            channel,
            machine: Box::pin(machine),
        })
    }
    pub fn price(&self) -> u64 {
        self.channel.permit.price()
    }
    pub fn idle(&self) -> bool {
        self.channel.ready.get()
    }

    pub fn poll(
        &mut self,
        head: usize,
        fee: u64,
        seen: &mut Exploration,
        work: &mut Work,
    ) -> Option<(usize, u64)> {
        assert_eq!(fee, self.price());
        let c = &self.channel;
        if c.ready.take() {
            c.command.set(Some(head));
        }
        let mut context = Context::from_waker(Waker::noop());
        assert!(self.machine.as_mut().poll(&mut context).is_pending());
        let actual = c.permit.receipt();
        assert_eq!(actual, fee);
        work.read_bytes += actual;
        seen.probes += c.probes.take();
        seen.jumps += c.jumps.take();
        let hit = c.link.take();
        seen.transitions += u64::from(hit.is_some());
        debug_assert!(hit.is_some() || self.idle() || self.price() > 0);
        hit
    }
}

impl Relation {
    async fn funded_first(
        &self,
        h: usize,
        start: usize,
        end: usize,
        fee: &Permit,
    ) -> Option<usize> {
        let mut lo = fee.at(&self.by_subject, h).await as usize;
        let mut hi = fee.at(&self.by_subject, h + 1).await as usize;
        let label = |i| self.mapping.funded_group(i, &self.by_label, false, fee);
        if hi == lo + 1 {
            if !(start..end).contains(&label(lo).await) {
                return None;
            }
            return Some(label(lo).await);
        }
        let stop = hi;
        if start > 0 {
            while lo < hi {
                let mid = lo + (hi - lo) / 2;
                if label(mid).await < start {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
        }
        let first = lo;
        hi = stop;
        if end < self.p.len() {
            while lo < hi {
                let mid = lo + (hi - lo) / 2;
                if label(mid).await < end {
                    lo = mid + 1;
                } else {
                    hi = mid;
                }
            }
        }
        if first >= hi {
            None
        } else {
            Some(label(first).await)
        }
    }

    async fn funded_forward(&self, h: usize, terms: &Range<usize>, stream: &Channel) {
        let fee = &stream.permit;
        let mut start = terms.start;
        let n = self.subjects.len();
        while start < terms.end {
            let Some(t) = self.funded_first(h, start, terms.end, fee).await else {
                break;
            };
            stream.probe();
            let x = fee.get(&self.o, t).await;
            let rank = fee.lower(&self.subjects, 0, n, x, true).await;
            if rank == n {
                break;
            }
            let mut upper = rank;
            if fee.at(&self.subjects, rank).await == x {
                upper = n;
                let mut state = self.ranges.funded_begin(rank, fee).await;
                while !state.done() {
                    if let Some(g) = self.ranges.funded_hit(&mut state, fee).await {
                        if upper > rank + 1 {
                            upper = upper.min(self.ranges.funded_span(g, fee).await.end);
                        }
                        stream.emit(g, x).await;
                    }
                }
                if upper > rank + 1 {
                    upper = upper.min(
                        self.ranges
                            .funded_next_start(rank, self.heads(), n, fee)
                            .await,
                    );
                    stream.jump(upper > rank + 1);
                }
            }
            if upper == n {
                break;
            }
            let floor = fee.at(&self.subjects, upper).await;
            start = fee.lower(&self.o, t + 1, terms.end, floor, false).await;
        }
    }

    async fn funded_reverse(&self, h: usize, terms: &Range<usize>, stream: &Channel) {
        let fee = &stream.permit;
        let owners = self.ranges.funded_span(h, fee).await;
        let (mut i, mut t) = (owners.start, terms.start);
        while i < owners.end && t < terms.end {
            let s = fee.at(&self.subjects, i).await;
            let o = fee.get(&self.o, t).await;
            stream.probe();
            if s < o {
                let next = fee.lower(&self.subjects, i + 1, owners.end, o, true).await;
                stream.jump(next > i + 1);
                i = next;
            } else if s > o {
                let next = fee.lower(&self.o, t + 1, terms.end, s, false).await;
                stream.jump(next > t + 1);
                t = next;
            } else {
                let begin = fee.at(&self.by_label, t).await as usize;
                let end = fee.at(&self.by_label, t + 1).await as usize;
                for post in begin..end {
                    let g = self
                        .mapping
                        .funded_group(post, &self.by_subject, true, fee)
                        .await;
                    stream.emit(g, s).await;
                }
                i += 1;
                t += 1;
            }
        }
    }
}
