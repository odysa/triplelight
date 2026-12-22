//! Admit a new ownership range only after charging its complete
//! endpoint page. All leaves still own their original matrix rows.
use super::{partition, Entry, Plan, Writer};
use crate::{
    adaptive::{Policy, Projection, Relation, Strategy},
    contract::{Size, Triple},
    paged::{
        atlas::{Envelope, Header},
        guard, ARITY, ATLAS, LAZY,
    },
};
use std::io::{self, Write};

enum Source {
    Local {
        rows: Vec<Triple>,
        labels: [Vec<u64>; 2],
    },
    Ranked(Box<Projection>),
}

struct Strip {
    entry: Entry,
    source: Source,
}

impl Strip {
    fn new(rows: &[Triple], strategy: Strategy) -> Self {
        let mut entry = Entry::empty();
        for &row in rows {
            entry.extend(row)
        }
        if strategy.occurrence_order().is_some() {
            if let Some(plan) = Projection::prepare(rows) {
                return Self {
                    entry,
                    source: Source::Ranked(Box::new(plan)),
                };
            }
        }
        let mut labels = [vec![], vec![]];
        if entry.low[1] == entry.high[1] {
            for row in rows {
                labels[0].push(row[0]);
                labels[1].push(row[2]);
            }
            labels[0].dedup();
            labels[1].sort_unstable();
            labels[1].dedup();
        }
        Self {
            entry,
            source: Source::Local {
                rows: rows.to_vec(),
                labels,
            },
        }
    }

    fn emit(
        mut self,
        writer: &mut Writer,
        axis: Option<usize>,
        first: Option<Header>,
        strategy: Strategy,
    ) -> io::Result<()> {
        let leaf = match self.source {
            Source::Ranked(plan) => {
                let side = axis.map(|x| x / 2);
                match strategy.occurrence_order() {
                    Some(order) => plan.arranged(side, order),
                    _ => plan.finish(side),
                }
            }
            Source::Local { mut rows, labels } => {
                if let Some(axis) = axis {
                    let ids = &labels[axis / 2];
                    for row in &mut rows {
                        row[axis] = ids.binary_search(&row[axis]).unwrap() as u64;
                    }
                }
                let policy = Policy {
                    strategy,
                    ..Policy::default()
                };
                let n = rows.len();
                Relation::streamed(rows.into_iter().map(Ok), None, n, policy, |_, _, _| 1)?
            }
        };
        self.entry.bytes = Header::join(first, writer.payload(leaf)?)?;
        writer.push(0, self.entry)
    }

    /// The discounted bytes must cover all changes to the relation,
    /// including a possible change in which axis owns occurrences.
    fn offer(&self, axis: usize) -> (&[u64], usize) {
        let side = axis / 2;
        match &self.source {
            Source::Ranked(plan) => plan.offer(side),
            Source::Local { labels, .. } => {
                let ids = &labels[side];
                if ids.is_empty() {
                    return (ids, 0);
                }
                let n = ids.len();
                let excess = self.entry.high[axis] - self.entry.low[axis] - (n as u64 - 1);
                (
                    ids,
                    8 * (n * (64 - excess.leading_zeros() as usize)).div_ceil(64),
                )
            }
        }
    }

    fn include(&self, domain: &mut Envelope, axis: usize) -> Option<(usize, usize)> {
        let (ids, credit) = self.offer(axis);
        if ids.is_empty() {
            return None;
        }
        domain.push(self.entry.low[axis], self.entry.high[axis]);
        Some((ids.len(), credit))
    }

    fn page(strips: &[Self], domain: Envelope, header: Header) -> io::Result<Vec<u8>> {
        let lists: Vec<_> = strips.iter().map(|s| s.offer(header.axis).0).collect();
        let bytes = domain.encode(&lists)?;
        guard(bytes.len() == header.bytes)?;
        Ok(bytes)
    }
}

#[derive(Clone, Copy)]
struct Choice {
    header: Header,
    domain: Envelope,
}

/// Find disjoint groups within one radix page. Every interval can
/// lend S or O, never both. No assumption on predicate equality
/// between strips, only within one strip.
fn cuts(strips: &[Strip], limit: usize, charge: Option<usize>) -> Vec<Option<Choice>> {
    let n = strips.len();
    let mut best = vec![0; n + 1];
    let mut chosen = vec![None; n];
    for i in (0..n).rev() {
        best[i] = best[i + 1];
        for axis in [0, 2] {
            let mut domain = Envelope::default();
            let (mut q, mut raw) = (0, 0);
            let mut smallest = usize::MAX;
            for (j, s) in strips.iter().enumerate().skip(i).take(limit) {
                let Some((count, old)) = s.include(&mut domain, axis) else {
                    break;
                };
                q += count;
                raw += old;
                smallest = smallest.min(old);
                let Some(bytes) = domain.bytes(q) else {
                    continue;
                };
                // An arbitrary owner can trigger the first page read.
                // Every one must cover the entire page and its extra call.
                if charge.is_some_and(|fee| bytes as u128 + fee as u128 > smallest as u128) {
                    continue;
                }
                if raw > bytes && raw - bytes + best[j + 1] > best[i] {
                    best[i] = raw - bytes + best[j + 1];
                    chosen[i] = Some(Choice {
                        domain,
                        header: Header {
                            axis,
                            strips: j + 1 - i,
                            bytes,
                        },
                    });
                }
            }
        }
    }
    chosen
}

#[derive(Clone, Copy)]
struct Placement {
    strategy: Strategy,
    limit: usize,
    fee: Option<usize>,
}

fn flush(writer: &mut Writer, strips: &mut Vec<Strip>, placement: Placement) -> io::Result<()> {
    let choices = cuts(strips, placement.limit, placement.fee);
    let mut pending = std::mem::replace(strips, Vec::with_capacity(ARITY)).into_iter();
    while pending.len() > 0 {
        let index = choices.len() - pending.len();
        let Some(Choice { domain, header }) = choices[index] else {
            pending
                .next()
                .unwrap()
                .emit(writer, None, None, placement.strategy)?;
            continue;
        };
        let batch = &pending.as_slice()[..header.strips];
        writer.axis_page(&Strip::page(batch, domain, header)?)?;
        for (j, s) in pending.by_ref().take(header.strips).enumerate() {
            s.emit(
                writer,
                Some(header.axis),
                (j == 0).then_some(header),
                placement.strategy,
            )?;
        }
    }
    Ok(())
}

pub(crate) fn grouped(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    plan: Plan,
    limit: usize,
) -> io::Result<Size> {
    transfer(
        input,
        out,
        cap,
        plan,
        ATLAS,
        Placement {
            strategy: Strategy::Anchors,
            limit,
            fee: None,
        },
    )
}

pub(crate) fn deferred(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    plan: Plan,
    fee: Option<usize>,
    strategy: Strategy,
) -> io::Result<Size> {
    // Page admission prices the former uncoalesced RHS. Until both
    // orientation offers include masks, forbid that combination.
    guard(!matches!(strategy, Strategy::Coalesced { .. }))?;
    transfer(
        input,
        out,
        cap,
        plan,
        LAZY,
        Placement {
            strategy,
            limit: ARITY,
            fee,
        },
    )
}

fn transfer(
    input: impl IntoIterator<Item = io::Result<Triple>>,
    out: &mut dyn Write,
    cap: usize,
    plan: Plan,
    magic: &'static [u8; 8],
    mut placement: Placement,
) -> io::Result<Size> {
    guard((1..=ARITY).contains(&placement.limit))?;
    let mut writer = Writer::new(out, cap, Policy::default(), magic)?;
    let mut pending = Vec::with_capacity(ARITY);
    let count = partition::partition(input, cap, plan, |strip| {
        pending.push(Strip::new(strip, placement.strategy));
        if pending.len() == ARITY {
            flush(&mut writer, &mut pending, placement)?
        }
        Ok(())
    })?;
    // An image with just one leaf has no parent descriptor.
    if count <= cap as u64 {
        placement.limit = 0;
    }
    flush(&mut writer, &mut pending, placement)?;
    writer.finish(count, cap as u32)
}
