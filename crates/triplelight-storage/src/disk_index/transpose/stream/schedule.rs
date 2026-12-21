//! Score the original writer and a grid of bounded queues on exact
//! completion ordinals. Forecast and emission use the same transitions.
mod pool;
mod queue;
#[cfg(test)]
mod tests;

use super::{HEADER, Price, READ_BYTES, Slot, invalid};
use queue::{Action, Event, Queue};
use std::{fs::File, io, os::unix::fs::FileExt};

const TRACKS: [usize; 6] = [1, 2, 4, 8, 16, 32];
const ENTRY: usize = 36;
const OVERHEAD: usize = 64;
const _: () = assert!(READ_BYTES / 32 - OVERHEAD >= ENTRY + 6171);

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) enum Mode {
    Off,
    Auto,
    Fixed(usize),
    Pool,
    Mixed,
}

impl Mode {
    pub(super) fn configured() -> io::Result<Self> {
        match std::env::var("TL_POS_BUFFERS") {
            Err(std::env::VarError::NotPresent) => Ok(Self::Off),
            Ok(s) if s == "off" => Ok(Self::Off),
            Ok(s) if s == "auto" => Ok(Self::Auto),
            Ok(s) if s == "pool" => Ok(Self::Pool),
            Ok(s) if s == "mixed" => Ok(Self::Mixed),
            Ok(s) => s
                .parse()
                .ok()
                .filter(|k| TRACKS.contains(k))
                .map(Self::Fixed)
                .ok_or_else(|| invalid("invalid POS writer buffer count")),
            _ => Err(invalid("invalid POS writer buffer count")),
        }
    }
}

#[derive(Default)]
pub(super) struct Choice {
    tracks: usize,
    pooled: bool,
    expected: Option<usize>,
}

fn event(slots: &[Slot], id: usize, arm: usize) -> Event {
    let slot = slots[id];
    let next = slots
        .get(id + 1)
        .filter(|s| s.arrival > slot.arrival)
        .map(|s| (s.arrival, usize::from(s.size(arm))));
    Event {
        id: id as u32,
        arrival: slot.arrival,
        length: usize::from(slot.size(arm)),
        next,
    }
}

fn completion_order(slots: &[Slot], arm: usize) -> impl Iterator<Item = Event> {
    slots
        .iter()
        .map(move |slot| event(slots, (slot.packed >> 32) as usize, arm))
}

fn original(slots: &[Slot], arm: usize) -> usize {
    let (mut body, mut entries, mut runs) = (0, 0, 0);
    let mut previous = None;
    for frame in completion_order(slots, arm) {
        if previous != Some(frame.id)
            || body + frame.length > READ_BYTES * 3 / 4
            || entries + ENTRY > READ_BYTES / 4
        {
            runs += 1;
            body = 0;
            entries = 0;
        }
        previous = Some(frame.id + 1);
        body += frame.length;
        entries += ENTRY;
    }
    runs
}

pub(super) fn choose(
    slots: &mut [Slot],
    mode: Mode,
    arms: &[(&str, Price)],
    trace: bool,
) -> io::Result<Choice> {
    if mode == Mode::Off {
        return Ok(Choice::default());
    }
    // Logical rank -> arrival already exists. Store the inverse in a
    // disjoint bit range until the final offset scan overwrites it.
    for id in 0..slots.len() {
        let time = slots[id].arrival as usize;
        slots[time].packed |= (id as u64) << 32;
    }
    let mut first = Choice::default();
    for (arm, &(name, _)) in arms.iter().enumerate() {
        let mut best = original(slots, arm);
        let mut selected = 0;
        if trace {
            eprintln!("pos_buffers scenario={name} slots=0 cap={READ_BYTES} runs={best} cuts=0");
        }
        for k in TRACKS {
            if !matches!(mode, Mode::Auto | Mode::Mixed) && mode != Mode::Fixed(k) {
                continue;
            }
            let mut queue = Queue::new(k);
            for entry in completion_order(slots, arm) {
                queue.push(entry, |_| Ok(()))?;
            }
            let (runs, cuts) = queue.finish()?;
            if trace {
                let cap = READ_BYTES / k - OVERHEAD;
                eprintln!(
                    "pos_buffers scenario={name} slots={k} cap={cap} runs={runs} cuts={cuts}"
                );
            }
            if runs < best || mode == Mode::Fixed(k) {
                best = runs;
                selected = k;
            }
        }
        let mut pooled = false;
        if matches!(mode, Mode::Pool | Mode::Mixed) {
            let runs = pool::forecast(slots, arm, trace, name)?;
            if runs < best || mode == Mode::Pool {
                best = runs;
                pooled = true;
            }
        }
        if trace && pooled {
            eprintln!("pos_choice scenario={name} slots=pool runs={best}");
        } else if trace {
            eprintln!("pos_choice scenario={name} slots={selected} runs={best}");
        }
        if arm == 0 {
            first = Choice {
                tracks: selected,
                pooled,
                expected: Some(best),
            };
        }
    }
    Ok(first)
}

fn pair(
    file: &File,
    directory: u64,
    id: u32,
    slot: Slot,
    body: &[u8],
    entries: &[u8],
) -> io::Result<()> {
    file.write_all_at(body, HEADER + slot.offset())?;
    file.write_all_at(entries, directory + ENTRY as u64 * u64::from(id))
}

impl Choice {
    pub(super) fn check(&self, writes: usize) -> io::Result<()> {
        if self.expected.is_some_and(|n| writes != 2 * n) {
            return Err(invalid("POS write count differs from forecast"));
        }
        Ok(())
    }

    pub(super) fn buffer<'a>(
        &self,
        slots: &'a [Slot],
        file: &'a File,
        directory: u64,
    ) -> Option<Buffered<'a>> {
        if self.pooled {
            return Some(Buffered(Sink::Pool(Box::new(pool::Writer::new(
                slots, file, directory,
            )))));
        }
        if self.tracks == 0 {
            return None;
        }
        let cap = READ_BYTES / self.tracks - OVERHEAD;
        Some(Buffered(Sink::Fixed(Fixed {
            file,
            directory,
            slots,
            cap,
            pages: vec![0; self.tracks * cap],
            queue: Queue::new(self.tracks),
            writes: 0,
            inserted: 0,
            moved: 0,
        })))
    }
}

/// Consumes pre-encoded records. Knows no routing or decoding state.
pub(super) struct Buffered<'a>(Sink<'a>);

enum Sink<'a> {
    Fixed(Fixed<'a>),
    Pool(Box<pool::Writer<'a>>),
}

impl Buffered<'_> {
    pub(super) fn push(&mut self, id: u32, bytes: &[u8], entry: &[u8; ENTRY]) -> io::Result<()> {
        match &mut self.0 {
            Sink::Fixed(queue) => queue.push(id, bytes, entry),
            Sink::Pool(queue) => queue.push(id, bytes, entry),
        }
    }

    pub(super) fn finish(self, trace: bool) -> io::Result<usize> {
        match self.0 {
            Sink::Fixed(queue) => queue.finish(trace),
            Sink::Pool(queue) => queue.finish(trace),
        }
    }
}

struct Fixed<'a> {
    file: &'a File,
    directory: u64,
    slots: &'a [Slot],
    cap: usize,
    pages: Vec<u8>,
    queue: Queue,
    writes: usize,
    inserted: usize,
    moved: usize,
}

impl Fixed<'_> {
    fn push(&mut self, id: u32, bytes: &[u8], entry: &[u8; ENTRY]) -> io::Result<()> {
        self.queue
            .push(event(self.slots, id as usize, 0), |action| {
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
                    }
                    Action::Append(page, body, used) => {
                        let start = page * self.cap;
                        let at = start + self.cap - used - ENTRY;
                        self.pages[start + body..start + body + bytes.len()].copy_from_slice(bytes);
                        // Body grows right and directory grows left.
                        self.pages[at..at + ENTRY].copy_from_slice(entry);
                        self.inserted += bytes.len() + ENTRY;
                    }
                    Action::Flush(page, first, body, used) => {
                        let start = page * self.cap;
                        let (front, back) =
                            self.pages[start..start + self.cap].split_at_mut(self.cap - used);
                        back.as_chunks_mut::<ENTRY>().0.reverse();
                        self.moved += used / (2 * ENTRY) * (2 * ENTRY);
                        pair(
                            self.file,
                            self.directory,
                            first,
                            self.slots[first as usize],
                            &front[..body],
                            back,
                        )?;
                        self.writes += 2;
                    }
                }
                Ok(())
            })
    }

    fn finish(self, trace: bool) -> io::Result<usize> {
        let (runs, _) = self.queue.finish()?;
        if 2 * runs != self.writes {
            return Err(invalid("POS writer lost a run"));
        }
        if trace && std::env::var("TL_POS_COPY_TRACE").as_deref() == Ok("1") {
            eprintln!(
                "pos_baseline writer=fixed inserted={} moved={} total={}",
                self.inserted,
                self.moved,
                self.inserted + self.moved
            );
        }
        Ok(self.writes)
    }
}
