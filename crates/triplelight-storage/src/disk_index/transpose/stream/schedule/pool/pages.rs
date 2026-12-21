//! Logical page numbers are stable as live and free pages exchange
//! physical addresses. Neither link updates nor element copies are
//! required for unrelated runs when gathering a departing span.
use super::{PAGE, PAGES, RUNS, invalid};
use std::{fs::File, io, os::unix::fs::FileExt};

#[cfg(all(
    feature = "pos-vectored",
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos")
))]
mod vector;
#[cfg(all(
    feature = "pos-vectored",
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos")
))]
pub(super) const SCRATCH: usize = vector::SCRATCH;
#[cfg(not(all(
    feature = "pos-vectored",
    target_pointer_width = "64",
    any(target_os = "linux", target_os = "macos")
)))]
pub(super) const SCRATCH: usize = 0;

const NONE: u16 = u16::MAX;
const _: () = assert!(PAGES < NONE as usize);

#[derive(Clone, Copy)]
struct Ends {
    first: u16,
    last: u16,
}

impl Ends {
    const EMPTY: Self = Self {
        first: NONE,
        last: NONE,
    };
}

pub(super) struct Pages {
    #[cfg(all(
        feature = "pos-vectored",
        target_pointer_width = "64",
        any(target_os = "linux", target_os = "macos")
    ))]
    emitter: Option<vector::Emitter>,
    data: Vec<[u8; PAGE]>,
    streams: [Ends; 2 * RUNS],
    next: [u16; PAGES],
    location: [u16; PAGES],
    occupant: [u16; PAGES],
    // Scalar destination votes or a vector free-page map. The two
    // policies cannot change while the writer owns any of these pages.
    scratch: [u16; PAGES],
    free: u16,
    inserted: usize,
    grants: usize,
    retired: usize,
    swaps: usize,
    stationary: usize,
}

impl Pages {
    pub(super) fn new() -> Self {
        let positions = std::array::from_fn(|i| i as u16);
        Self {
            #[cfg(all(
                feature = "pos-vectored",
                target_pointer_width = "64",
                any(target_os = "linux", target_os = "macos")
            ))]
            emitter: vector::Emitter::configured(),
            data: vec![[0; PAGE]; PAGES],
            streams: [Ends::EMPTY; 2 * RUNS],
            next: std::array::from_fn(|i| if i + 1 == PAGES { NONE } else { i as u16 + 1 }),
            location: positions,
            occupant: positions,
            scratch: [0; PAGES],
            free: 0,
            inserted: 0,
            grants: 0,
            retired: 0,
            swaps: 0,
            stationary: 0,
        }
    }

    fn claim(&mut self, stream: usize) -> io::Result<u16> {
        #[cfg(all(
            feature = "pos-vectored",
            target_pointer_width = "64",
            any(target_os = "linux", target_os = "macos")
        ))]
        if let Some(emitter) = &self.emitter
            && emitter.mapped()
        {
            return emitter.claim(&mut self.scratch, self.streams[stream].last);
        }
        let _ = stream;
        let page = self.free;
        if page == NONE {
            return Err(invalid("POS pool grant exceeded the page budget"));
        }
        self.free = self.next[page as usize];
        Ok(page)
    }

    fn extend(&mut self, stream: usize) -> io::Result<()> {
        let page = self.claim(stream)?;
        self.next[page as usize] = NONE;
        let ends = &mut self.streams[stream];
        if ends.last == NONE {
            ends.first = page;
        } else {
            self.next[ends.last as usize] = page;
        }
        ends.last = page;
        self.grants += 1;
        Ok(())
    }

    pub(super) fn append(
        &mut self,
        stream: usize,
        prior: usize,
        mut data: &[u8],
    ) -> io::Result<()> {
        let mut offset = prior % PAGE;
        while !data.is_empty() {
            if offset == 0 {
                self.extend(stream)?;
            }
            let tail = self.streams[stream].last;
            if tail == NONE {
                return Err(invalid("missing partial POS page"));
            }
            let page = self.location[tail as usize] as usize;
            let n = data.len().min(PAGE - offset);
            self.data[page][offset..offset + n].copy_from_slice(&data[..n]);
            self.inserted += n;
            data = &data[n..];
            offset = 0;
        }
        Ok(())
    }

    pub(super) fn write(
        &mut self,
        file: &File,
        stream: usize,
        bytes: usize,
        offset: u64,
    ) -> io::Result<()> {
        #[cfg(all(
            feature = "pos-vectored",
            target_pointer_width = "64",
            any(target_os = "linux", target_os = "macos")
        ))]
        if let Some(emitter) = &mut self.emitter {
            let ends = self.streams[stream];
            let count = bytes.div_ceil(PAGE);
            if count == 0 || count > PAGES || ends.first == NONE {
                return Err(invalid("invalid POS vector span"));
            }
            let mut head = ends.first;
            let ranges = (0..count).map(|index| {
                if head == NONE || (head == ends.last) != (index + 1 == count) {
                    return Err(invalid("invalid POS vector length"));
                }
                let start = self.location[head as usize] as usize * PAGE;
                head = self.next[head as usize];
                Ok(start..start + (bytes - index * PAGE).min(PAGE))
            });
            emitter.write(file, self.data.as_flattened(), offset, ranges)?;
            if head != NONE {
                return Err(invalid("extra POS vector pages"));
            }
            if emitter.mapped() {
                let mut item = ends.first;
                while item != NONE {
                    vector::Emitter::release(&mut self.scratch, item)?;
                    item = self.next[item as usize];
                }
            } else if emitter.preserve() {
                self.next[ends.last as usize] = self.free;
                self.free = ends.first;
            } else {
                let mut item = ends.first;
                while item != NONE {
                    let next = self.next[item as usize];
                    self.next[item as usize] = self.free;
                    self.free = item;
                    item = next;
                }
            }
            self.streams[stream] = Ends::EMPTY;
            self.retired += count;
            self.stationary += 1;
            return Ok(());
        }
        file.write_all_at(self.gather(stream, bytes)?, offset)
    }

    /// Each page votes for the unique start keeping its bytes in place.
    /// Ties prefer the smaller address. No valid votes implies start zero.
    fn destination(&mut self, ends: Ends, count: usize) -> io::Result<usize> {
        if count == 0 || count > PAGES || ends.first == NONE {
            return Err(invalid("invalid POS span length"));
        }
        if count == 1 {
            return Ok(self.location[ends.first as usize] as usize);
        }
        let votes = &mut self.scratch;
        votes.fill(0);
        let mut best = 0;
        let mut page = ends.first;
        for j in 0..count {
            if page == NONE {
                return Err(invalid("short POS page list"));
            }
            let source = self.location[page as usize] as usize;
            if let Some(at) = source.checked_sub(j).filter(|&at| at + count <= PAGES) {
                votes[at] += 1;
                if votes[at] > votes[best] || votes[at] == votes[best] && at < best {
                    best = at;
                }
            }
            page = self.next[page as usize];
        }
        Ok(best)
    }

    /// Place the chain in logical order with at most one exchange per
    /// departing page. The returned borrow excludes reuse until written.
    pub(super) fn gather(&mut self, stream: usize, bytes: usize) -> io::Result<&[u8]> {
        let ends = std::mem::replace(&mut self.streams[stream], Ends::EMPTY);
        let count = bytes.div_ceil(PAGE);
        let first = self.destination(ends, count)?;
        let mut page = ends.first;
        let before = self.swaps;
        for target in first..first + count {
            let current = page as usize;
            let source = self.location[current] as usize;
            if target != source {
                let other = self.occupant[target] as usize;
                self.data.swap(source, target);
                self.location.swap(current, other);
                self.occupant.swap(source, target);
                self.swaps += 1;
            }
            let following = self.next[current];
            if (page == ends.last) != (target + 1 == first + count) {
                return Err(invalid("wrong POS page tail"));
            }
            self.next[current] = self.free;
            self.free = page;
            page = following;
        }
        if page != NONE {
            return Err(invalid("overlong POS page list"));
        }
        self.retired += count;
        self.stationary += usize::from(self.swaps == before);
        let start = first * PAGE;
        Ok(&self.data.as_flattened()[start..start + bytes])
    }

    fn validate_free(&self) -> io::Result<()> {
        #[cfg(all(
            feature = "pos-vectored",
            target_pointer_width = "64",
            any(target_os = "linux", target_os = "macos")
        ))]
        if let Some(emitter) = &self.emitter
            && emitter.mapped()
        {
            return vector::Emitter::check(&self.scratch);
        }
        let mut next = self.free;
        for _ in 0..PAGES {
            if next == NONE {
                return Err(invalid("lost POS page"));
            }
            next = self.next[next as usize];
        }
        if next != NONE {
            return Err(invalid("POS free page cycle"));
        }
        Ok(())
    }

    pub(super) fn finish(self, trace: bool) -> io::Result<(usize, usize)> {
        if self.grants != self.retired
            || self.swaps > self.grants
            || self
                .streams
                .iter()
                .any(|s| s.first != NONE || s.last != NONE)
            || self
                .location
                .iter()
                .enumerate()
                .any(|(i, &j)| self.occupant[j as usize] as usize != i)
        {
            return Err(invalid("POS page retirement mismatch"));
        }
        self.validate_free()?;
        if trace {
            #[cfg(all(
                feature = "pos-vectored",
                target_pointer_width = "64",
                any(target_os = "linux", target_os = "macos")
            ))]
            if let Some(emitter) = &self.emitter {
                emitter.trace();
            }
            let moved = self.swaps * PAGE * 2;
            eprintln!(
                "pos_copies inserted={} swaps={} moved={moved} stationary={} total={}",
                self.inserted,
                self.swaps,
                self.stationary,
                self.inserted + moved
            );
        }
        Ok((self.grants, self.inserted))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn scalar() -> Pages {
        #[cfg(all(
            feature = "pos-vectored",
            target_pointer_width = "64",
            any(target_os = "linux", target_os = "macos")
        ))]
        return Pages {
            emitter: None,
            ..Pages::new()
        };
        #[cfg(not(all(
            feature = "pos-vectored",
            target_pointer_width = "64",
            any(target_os = "linux", target_os = "macos")
        )))]
        Pages::new()
    }

    #[test]
    fn stationary_pages_can_begin_at_a_nonzero_address() {
        let mut store = scalar();
        store.append(0, 0, &[7; 1111]).unwrap();
        store.append(1, 0, &[8; 2123]).unwrap();
        assert_eq!(store.gather(1, 2123).unwrap(), &[8; 2123]);
        assert_eq!(store.gather(0, 1111).unwrap(), &[7; 1111]);
        assert_eq!((store.swaps, store.stationary), (0, 2));
        assert_eq!(store.finish(false).unwrap(), (8, 3234));
    }

    #[test]
    fn displaced_live_pages_keep_both_links_and_data() {
        let mut store = scalar();
        for i in 0..PAGES {
            store
                .append(i % 2, i / 2 * PAGE, &[(i % 251) as u8; PAGE])
                .unwrap();
        }
        assert!(store.append(2, 0, &[1]).is_err());
        for stream in 0..2 {
            let bytes = store.gather(stream, PAGES / 2 * PAGE).unwrap();
            for (j, page) in bytes.as_chunks::<PAGE>().0.iter().enumerate() {
                assert_eq!(page, &[((2 * j + stream) % 251) as u8; PAGE]);
            }
        }
        assert!(store.swaps > 0 && store.swaps <= PAGES);
        assert_eq!(store.finish(false).unwrap(), (PAGES, PAGES * PAGE));
    }
}
