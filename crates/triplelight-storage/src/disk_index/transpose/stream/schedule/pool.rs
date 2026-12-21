//! A common pool of movable pages, with no gather buffer. The control
//! plane admits exactly the pages that the linked streams will consume.
mod control;
mod pages;
#[cfg(test)]
mod tests;

use super::{ENTRY, Event, HEADER, READ_BYTES, Slot, completion_order, event, invalid, pair};
use control::{Action, Control};
use pages::Pages;
use std::{fs::File, io};

const PAGE: usize = 512;
const PAGES: usize = 496;
const RUNS: usize = 96;
const RESERVED: usize = READ_BYTES - PAGES * PAGE;
const METADATA: usize =
    size_of::<Writer<'static>>() + size_of::<super::Buffered<'static>>() + pages::SCRATCH;
const _: () = assert!(METADATA <= RESERVED);
const _: () = assert!(RUNS <= u128::BITS as usize && PAGE * (PAGES - 1) >= 6171);

pub(super) fn forecast(slots: &[Slot], arm: usize, trace: bool, name: &str) -> io::Result<usize> {
    let mut plan = Control::new();
    for frame in completion_order(slots, arm) {
        plan.push(frame, |_| Ok(()))?;
    }
    let summary = plan.finish()?;
    if trace {
        summary.trace(name, METADATA);
    }
    Ok(summary.runs())
}

pub(super) struct Writer<'a> {
    file: &'a File,
    slots: &'a [Slot],
    directory: u64,
    plan: Control,
    pages: Pages,
    writes: usize,
    payload_bytes: usize,
    entry_bytes: usize,
}

impl<'a> Writer<'a> {
    pub(super) fn new(slots: &'a [Slot], file: &'a File, directory: u64) -> Self {
        Self {
            file,
            slots,
            directory,
            plan: Control::new(),
            pages: Pages::new(),
            writes: 0,
            payload_bytes: 0,
            entry_bytes: 0,
        }
    }

    pub(super) fn push(&mut self, id: u32, bytes: &[u8], entry: &[u8; ENTRY]) -> io::Result<()> {
        self.plan.push(event(self.slots, id as usize, 0), |action| {
            match action {
                Action::Direct => {
                    pair(
                        self.file,
                        self.directory,
                        id,
                        self.slots[id as usize],
                        bytes,
                        entry,
                    )?;
                    self.writes += 2;
                    self.payload_bytes += bytes.len();
                    self.entry_bytes += ENTRY;
                }
                Action::Append {
                    slot,
                    body,
                    entries,
                } => {
                    self.pages.append(2 * slot, body, bytes)?;
                    self.pages.append(2 * slot + 1, entries, entry)?;
                }
                Action::Retire {
                    slot,
                    first,
                    body,
                    entries,
                } => {
                    self.pages.write(
                        self.file,
                        2 * slot,
                        body,
                        HEADER + self.slots[first as usize].offset(),
                    )?;
                    self.pages.write(
                        self.file,
                        2 * slot + 1,
                        entries,
                        self.directory + ENTRY as u64 * u64::from(first),
                    )?;
                    self.writes += 2;
                    self.payload_bytes += body;
                    self.entry_bytes += entries;
                }
            }
            Ok(())
        })
    }

    pub(super) fn finish(self, trace: bool) -> io::Result<usize> {
        let summary = self.plan.finish()?;
        let (grants, inserted) = self.pages.finish(trace)?;
        summary.check(self.writes, grants, inserted)?;
        if self.entry_bytes != ENTRY * self.slots.len()
            || self.payload_bytes as u64 + HEADER != self.directory
        {
            return Err(invalid(
                "pooled POS writer emitted the wrong number of bytes",
            ));
        }
        if trace {
            eprintln!(
                "pos_emitted body={} directory={} header_footer=56",
                self.payload_bytes, self.entry_bytes
            );
        }
        Ok(self.writes)
    }
}
