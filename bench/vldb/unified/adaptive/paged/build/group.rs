//! Admit a new ownership range only after charging its complete
//! endpoint page. All leaves still own their original matrix rows.
use super::{partition, Entry, Plan, Writer};
use crate::{
    adaptive::{Policy, Relation, Strategy},
    contract::{Size, Triple},
    paged::{
        atlas::{Envelope, Header},
        guard, ARITY, ATLAS, LAZY,
    },
};
use std::io::{self, Write};

struct Strip {
    rows: Vec<Triple>,
    entry: Entry,
    labels: [Vec<u64>; 2],
}

impl Strip {
    fn new(rows: &[Triple]) -> Self {
        let mut entry = Entry::empty();
        for &row in rows {
            entry.extend(row)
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
            rows: rows.to_vec(),
            labels,
        }
    }

    fn emit(
        &mut self,
        writer: &mut Writer,
        axis: Option<usize>,
        first: Option<Header>,
        strategy: Strategy,
    ) -> io::Result<()> {
        if let Some(axis) = axis {
            let ids = &self.labels[axis / 2];
            for row in &mut self.rows {
                row[axis] = ids.binary_search(&row[axis]).unwrap() as u64;
            }
        }
        let policy = Policy {
            strategy,
            ..Policy::default()
        };
        let leaf = Relation::streamed(
            self.rows.iter().copied().map(Ok),
            None,
            self.rows.len(),
            policy,
            |_, _, _| 1,
        )?;
        self.entry.bytes = Header::join(first, writer.payload(leaf)?)?;
        writer.push(0, self.entry)
    }

    /// Replacing a global coordinate by [0,d) retains the header
    /// but removes all gap words. Return the two additive charges.
    fn include(&self, domain: &mut Envelope, axis: usize) -> Option<(usize, usize)> {
        let n = self.labels[axis / 2].len();
        if n == 0 {
            return None;
        }
        domain.push(self.entry.low[axis], self.entry.high[axis]);
        let excess = self.entry.high[axis] - self.entry.low[axis] - (n as u64 - 1);
        Some((
            n,
            8 * (n * (64 - excess.leading_zeros() as usize)).div_ceil(64),
        ))
    }

    fn page(strips: &[Self], domain: Envelope, header: Header) -> io::Result<Vec<u8>> {
        let lists: Vec<_> = strips
            .iter()
            .map(|s| s.labels[header.axis / 2].as_slice())
            .collect();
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
    let mut i = 0;
    while i < strips.len() {
        let Some(Choice { domain, header }) = choices[i] else {
            strips[i].emit(writer, None, None, placement.strategy)?;
            i += 1;
            continue;
        };
        let batch = &mut strips[i..i + header.strips];
        writer.axis_page(&Strip::page(batch, domain, header)?)?;
        for (j, s) in batch.iter_mut().enumerate() {
            s.emit(
                writer,
                Some(header.axis),
                (j == 0).then_some(header),
                placement.strategy,
            )?;
        }
        i += header.strips;
    }
    strips.clear();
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
        pending.push(Strip::new(strip));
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
