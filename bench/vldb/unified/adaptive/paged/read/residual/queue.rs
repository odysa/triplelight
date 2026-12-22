//! The heap moves only a key, a file position and an arena index.
//! A vacated cell carries the free-list link in the same allocation.
use super::{guard, Archive, Closed, Meter, Query, Retain, Run, Span, Stage, Traffic, Triple};
use std::io::{self, Read, Seek};
use std::{cmp::Reverse, collections::BinaryHeap};

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Ticket {
    key: Triple,
    start: u64,
    slot: usize,
}

enum Cell {
    Closed(Closed),
    Ready(Run),
    Free(usize),
}

pub(super) struct Front {
    heap: BinaryHeap<Reverse<Ticket>>,
    cells: Vec<Cell>,
    free: usize,
    rows: usize,
    payload: usize,
    meter: Meter,
}

impl Front {
    pub(super) fn scan<R: Read + Seek>(
        archive: &mut Archive<R>,
        q: Query<'_>,
        t: &mut Traffic,
        plan: Retain,
        emit: &mut dyn FnMut(Triple) -> bool,
    ) -> io::Result<Meter> {
        let mut front = Self::new(archive.root, t);
        while let Some((mut ticket, limit)) = front.take() {
            if let Some(page) = front.closed(ticket) {
                let span = page.span;
                if span.height > 0 {
                    let children = archive.select(span, t, |e, child| {
                        let high = q.order.map(|i| e.high[i]);
                        Some((q.order.map(|i| e.low[i]), Closed { span: child, high }))
                    })?;
                    front.expand(ticket, children, t);
                    continue;
                }
                let mut stage = Stage::new(ticket.key, page, limit, plan);
                t.schedule.upper_bytes += u128::from(span.bytes);
                let finished = archive.consume(span, q, None, t, &mut |row| {
                    let key = q.order.map(|i| row[i]);
                    // Match the reference callback at exact capacity.
                    // A fully stalled page stops on its last item,
                    // before any trailing local cursor probes.
                    stage.accept(key, &mut front.meter, || emit(row)) && !stage.full()
                })?;
                guard(stage.valid)?;
                t.schedule.direct += stage.direct as u64;
                if !finished && !stage.full() {
                    break;
                }
                guard(stage.left == 0)?;
                if let Some(run) = stage.run {
                    ticket.key = stage.first;
                    front.suspend(ticket, run, t);
                } else {
                    front.release(ticket);
                }
                continue;
            }
            loop {
                let mut row = [0; 3];
                for (i, k) in q.order.into_iter().enumerate() {
                    row[k] = ticket.key[i];
                }
                if !emit(row) {
                    return Ok(front.meter);
                }
                if !front.advance(&mut ticket) {
                    front.release(ticket);
                    break;
                }
                if ticket.key > limit {
                    front.resume(ticket, t);
                    break;
                }
            }
        }
        Ok(front.meter)
    }

    fn new(root: Span, t: &mut Traffic) -> Self {
        let mut front = Self {
            heap: BinaryHeap::new(),
            cells: Vec::new(),
            free: usize::MAX,
            rows: 0,
            payload: 0,
            meter: Meter {
                active: true,
                fixed: size_of::<Self>() + size_of::<Stage>() + size_of::<Ticket>(),
                ..Meter::default()
            },
        };
        front.close(
            [0; 3],
            Closed {
                span: root,
                high: [u64::MAX; 3],
            },
            t,
        );
        front
    }

    fn close(&mut self, key: Triple, page: Closed, t: &mut Traffic) {
        let slot = if self.free == usize::MAX {
            self.cells.push(Cell::Closed(page));
            self.cells.len() - 1
        } else {
            let slot = self.free;
            let Cell::Free(link) = self.cells[slot] else {
                unreachable!()
            };
            self.free = link;
            self.cells[slot] = Cell::Closed(page);
            slot
        };
        self.resume(
            Ticket {
                key,
                start: page.span.start,
                slot,
            },
            t,
        );
    }

    fn resume(&mut self, ticket: Ticket, t: &mut Traffic) {
        self.heap.push(Reverse(ticket));
        t.local.sorted += 1;
        t.local.buffered += 1;
        let heap = self.heap.capacity() * size_of::<Ticket>();
        let arena = self.cells.capacity() * size_of::<Cell>();
        self.meter.peak_heap = self.meter.peak_heap.max(heap);
        self.meter.peak_arena = self.meter.peak_arena.max(arena);
        self.meter.peak_payload = self.meter.peak_payload.max(self.payload);
        let s = &mut t.schedule;
        s.pushes += 1;
        s.peak_heads = s.peak_heads.max(self.heap.len());
        s.peak_rows = s.peak_rows.max(self.rows);
        s.peak_queue_bytes = s.peak_queue_bytes.max(heap + arena + self.payload);
    }

    fn take(&mut self) -> Option<(Ticket, Triple)> {
        let Reverse(ticket) = self.heap.pop()?;
        let limit = self
            .heap
            .peek()
            .map_or([u64::MAX; 3], |Reverse(other)| other.key);
        Some((ticket, limit))
    }

    fn closed(&self, ticket: Ticket) -> Option<Closed> {
        match &self.cells[ticket.slot] {
            Cell::Closed(page) => Some(*page),
            Cell::Ready(_) => None,
            Cell::Free(_) => unreachable!(),
        }
    }

    fn expand(&mut self, ticket: Ticket, children: Vec<(Triple, Closed)>, t: &mut Traffic) {
        self.release(ticket);
        let bytes = children.capacity() * size_of::<(Triple, Closed)>();
        self.meter.peak_children = self.meter.peak_children.max(bytes);
        for (key, child) in children {
            self.close(key, child, t);
        }
    }

    fn suspend(&mut self, ticket: Ticket, run: Run, t: &mut Traffic) {
        let (rows, bytes) = run.charge();
        self.rows += rows;
        self.payload += bytes;
        t.local.buffered += rows as u64;
        t.schedule.staged += rows as u64;
        self.cells[ticket.slot] = Cell::Ready(run);
        self.resume(ticket, t);
    }

    fn advance(&mut self, ticket: &mut Ticket) -> bool {
        let Cell::Ready(run) = &mut self.cells[ticket.slot] else {
            unreachable!()
        };
        let (remaining, bytes) = run.charge();
        self.rows -= 1;
        if remaining == 1 {
            self.payload -= bytes;
        }
        let Some(next) = run.advance(&mut self.meter) else {
            return false;
        };
        ticket.key = next;
        true
    }

    fn release(&mut self, ticket: Ticket) {
        self.cells[ticket.slot] = Cell::Free(self.free);
        self.free = ticket.slot;
    }
}
