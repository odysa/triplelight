//! A query-local archive cache. No eviction is permitted by
//! the offline comparator. Each node is named by its exclusive
//! end offset in the postorder file.
mod cover;
use self::cover::{Credits, Offer};
use super::{Archive, Demands, Entry, Round, Search, Span, Traffic};
use crate::adaptive::{Flow, Registry, Residency, Stored};
use std::{
    collections::BTreeMap,
    io::{self, Read, Seek},
};

#[derive(PartialEq, Eq, Clone, Copy)]
pub(crate) enum Billing {
    Matched,
    Paired,
    Shared,
    Prune,
    Choose,
    Forced,
    Combined(Tariff),
}

#[derive(PartialEq, Eq, Clone, Copy)]
pub(crate) enum Tariff {
    Layer(u64),
    Position(u64),
}

impl Tariff {
    fn fee(self, positions: u64) -> u64 {
        match self {
            Self::Layer(x) => x,
            Self::Position(x) => x * positions,
        }
    }

    fn check(self, root: Span) -> io::Result<()> {
        // A lane never expands an ID twice. At most 128 lanes, up
        // to two distinct endpoint labels per row plus its own seed.
        let bound = 128 * (2 * u128::from(root.rows) + 1);
        let max = u128::from(u64::MAX - root.bytes) / bound;
        if self.fee(1) == 0 || u128::from(self.fee(1)) > max {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "combined price out of range",
            ));
        }
        Ok(())
    }
}

#[derive(Default)]
pub(crate) struct Epoch {
    pub(crate) active: [u64; 2],
    pub(crate) advance: [u64; 2],
    pub(crate) missing: usize,
    pub(crate) opened: usize,
    pub(crate) paid: u64,
    pub(crate) dual: u64,
    pub(crate) forced: u64,
    pub(crate) residual: u64,
    pub(crate) digest: u64,
    pub(crate) visited: u64,
    pub(crate) executed: u64,
    pub(crate) positions: u64,
    pub(crate) work: u64,
}

#[derive(Default)]
pub(crate) struct Account {
    pub(crate) accepted: Vec<usize>,
    pub(crate) epochs: Vec<Epoch>,
    pub(crate) flow: Flow,
    pub(crate) residency: Residency,
}

enum Node {
    Directory(Vec<(Entry, Span)>),
    Image(Stored),
}

#[derive(Default)]
struct Cache(BTreeMap<u64, Node>);

impl Cache {
    fn open<R: Read + Seek>(
        &mut self,
        source: &mut Archive<R>,
        spans: Vec<Span>,
        registry: &mut Registry,
        t: &mut Traffic,
        epoch: &mut Epoch,
    ) -> io::Result<()> {
        let before = t.directory + t.images;
        epoch.opened = spans.len();
        assert!(!spans.is_empty());
        for span in spans {
            let block = if span.height == 0 {
                Node::Image(registry.store(source.leaf(span, t)?, &mut t.local)?)
            } else {
                Node::Directory(source.select(span, t, |e, s| Some((e, s)))?)
            };
            assert!(self.0.insert(span.start + span.bytes, block).is_none());
            t.local.buffered += 1;
        }
        epoch.paid = t.directory + t.images - before;
        Ok(())
    }
}

#[derive(Default)]
struct Survey<'a> {
    misses: Vec<Offer>,
    hits: Vec<(&'a Stored, [u64; 2])>,
    blocked: [u64; 2],
    visited: u64,
}

struct View<'a, 'b, R> {
    cache: &'a Cache,
    archive: &'b Archive<R>,
    demands: &'b Demands,
    predicate: u64,
}

impl<'a, R: Read + Seek> View<'a, '_, R> {
    fn inspect(&self, span: Span, users: [u64; 2], found: &mut Survey<'a>) -> io::Result<()> {
        if span.rows == 0 {
            return Ok(());
        }
        found.visited += 1;
        match self.cache.0.get(&(span.start + span.bytes)) {
            None => {
                let bytes = if span.height == 0 {
                    span.bytes
                } else {
                    self.archive.directory(span)?.1
                };
                found.misses.push(Offer::block(span, users, bytes));
                for (blocked, mask) in found.blocked.iter_mut().zip(users) {
                    *blocked |= mask;
                }
            }
            Some(Node::Image(leaf)) => found.hits.push((leaf, users)),
            Some(Node::Directory(children)) => {
                for &(entry, child) in children {
                    if !entry.contains(1, self.predicate) {
                        continue;
                    }
                    let below = self.demands.pending(entry, users);
                    if below != [0, 0] {
                        self.inspect(child, below, found)?;
                    }
                }
            }
        }
        Ok(())
    }
}

struct Request {
    pairs: Vec<[usize; 2]>,
    billing: Billing,
}

impl Request {
    fn start(
        demands: &Demands,
        billing: Billing,
        t: &mut Traffic,
        epoch: &mut Epoch,
    ) -> Option<Self> {
        let pairs = if billing == Billing::Matched {
            let mut round = Round::default();
            epoch.active = demands.choose(false, &mut round, &mut t.local);
            round.selected
        } else {
            let pairs: Vec<_> = demands.unresolved().collect();
            t.local.buffered += pairs.len() as u64;
            for &[i, j] in &pairs {
                epoch.active[0] |= 1 << i;
                epoch.active[1] |= 1 << j;
            }
            pairs
        };
        (!pairs.is_empty()).then_some(Self { pairs, billing })
    }

    fn plan(
        &self,
        demands: &Demands,
        survey: &mut Survey<'_>,
        credit: &mut Credits,
        epoch: &mut Epoch,
    ) -> Vec<Span> {
        epoch.missing = survey.misses.len();
        epoch.visited = survey.visited;
        if let Billing::Combined(tariff) = self.billing {
            for (side, counts) in demands.counts(epoch.active).into_iter().enumerate() {
                for (lane, n) in counts.into_iter().enumerate() {
                    if n != 0 {
                        survey.misses.push(Offer::layer(side, lane, tariff.fee(n)));
                    }
                }
            }
        } else {
            if self.billing == Billing::Matched && !survey.misses.is_empty() {
                return survey.misses.iter().filter_map(Offer::span).collect();
            }
            epoch.advance = std::array::from_fn(|i| epoch.active[i] & !survey.blocked[i]);
            if epoch.advance != [0, 0] {
                return Vec::new();
            }
        }
        credit.select(&survey.misses, &self.pairs, self.billing, epoch)
    }
}

impl Survey<'_> {
    fn execute(
        self,
        demands: &mut Demands,
        search: Search,
        t: &mut Traffic,
        flow: &mut Flow,
        registry: &mut Registry,
        epoch: &mut Epoch,
    ) -> io::Result<()> {
        let mut round = Round::default();
        let mut layer = demands.take(search, epoch.advance, &mut round, None, &mut t.local);
        epoch.positions = round.positions.iter().sum();
        let active = epoch.advance;
        let selected = self.hits.into_iter().filter_map(|(leaf, users)| {
            (users[0] & active[0] != 0 || users[1] & active[1] != 0).then_some(leaf)
        });
        epoch.executed = registry.expand(
            selected,
            &layer.frontier,
            &mut t.local,
            flow,
            &mut layer.output,
        )?;
        demands.commit(epoch.advance, layer.output, &mut round, &mut t.local);
        Ok(())
    }
}

pub(crate) fn retained<R: Read + Seek>(
    archive: &mut Archive<R>,
    search: Search,
    pairs: &[[u64; 2]],
    billing: Billing,
    t: &mut Traffic,
) -> io::Result<Account> {
    if let Billing::Combined(tariff) = billing {
        tariff.check(archive.root)?;
    }
    let mut demands = Demands::new(pairs, search.star, &mut t.local)?;
    let mut result = Account::default();
    let mut cache = Cache::default();
    let mut credit = Credits::default();
    let mut registry = Registry::new(search.predicate, search.expansion, search.access);
    let mut residual = 0;
    loop {
        let mut epoch = Epoch {
            residual,
            ..Epoch::default()
        };
        let Some(request) = Request::start(&demands, billing, t, &mut epoch) else {
            break;
        };
        let mut survey = Survey::default();
        let view = View {
            cache: &cache,
            archive,
            demands: &demands,
            predicate: search.predicate,
        };
        view.inspect(archive.root, epoch.active, &mut survey)?;
        let spans = request.plan(&demands, &mut survey, &mut credit, &mut epoch);
        t.local.buffered += (survey.hits.len() + survey.misses.len()) as u64;
        if spans.is_empty() {
            assert_ne!(epoch.advance, [0, 0]);
            assert_eq!(
                [0, 0],
                std::array::from_fn(|i| survey.blocked[i] & epoch.advance[i])
            );
            survey.execute(
                &mut demands,
                search,
                t,
                &mut result.flow,
                &mut registry,
                &mut epoch,
            )?;
        } else {
            cache.open(archive, spans, &mut registry, t, &mut epoch)?;
        }
        if billing != Billing::Matched {
            assert_eq!(
                u128::from(epoch.paid) + u128::from(epoch.work) + u128::from(epoch.residual),
                u128::from(residual) + 2 * u128::from(epoch.dual) - u128::from(epoch.forced)
            );
            residual = epoch.residual;
        }
        result.epochs.push(epoch);
        t.local.buffered += 1;
    }
    result.residency = registry.receipt();
    result.accepted = demands.finish(&mut t.local);
    Ok(result)
}
