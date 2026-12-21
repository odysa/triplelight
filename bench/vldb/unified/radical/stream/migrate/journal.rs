//! One sequential label ordinal per token. Within a head the log is
//! in label order. Within a label the log is in disjoint run order.
//! Two independent prefix sums determine both final slot numbers.
use super::super::super::{incidence::Map, packed::Scatter};
use super::{catalog::Encoded, mismatch, serial::Recorder, Bounds, BuildWork, Label, Writer};
use std::{
    collections::{btree_map::Entry, BTreeMap},
    fs::File,
    io::{self, BufReader, BufWriter, Read, Seek, Write},
};

const WINDOW: usize = 64 * 1024;

struct Ticket {
    ordinal: u32,
    count: u32,
}
#[derive(Clone, Copy, Default)]
struct Extent {
    begin: u32,
    end: u32,
}

pub(super) struct Journal<'a> {
    stream: BufWriter<&'a mut File>,
    limit: usize,
    labels: BTreeMap<Label, Ticket>,
    chains: Vec<(u32, u32)>,
    heads: Vec<Extent>,
}

impl<'a> Journal<'a> {
    pub fn new(file: &'a mut File, limit: usize) -> io::Result<Self> {
        if file.metadata()?.len() != 0 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "expected an empty token log",
            ));
        }
        file.rewind()?;
        Ok(Self {
            stream: BufWriter::with_capacity(WINDOW, file),
            limit,
            labels: BTreeMap::new(),
            chains: Vec::new(),
            heads: Vec::new(),
        })
    }
    fn register(&mut self, label: Label) -> io::Result<u32> {
        let n = self.labels.len();
        let ticket = match self.labels.entry(label) {
            Entry::Occupied(e) => e.into_mut(),
            Entry::Vacant(e) => {
                if n >= self.limit {
                    return Err(io::Error::new(
                        io::ErrorKind::Unsupported,
                        "distinct label limit reached",
                    ));
                }
                e.insert(Ticket {
                    ordinal: n as u32,
                    count: 0,
                })
            }
        };
        ticket.count += 1;
        Ok(ticket.ordinal)
    }

    /// Free each tree entry as the catalog is packed. No token is
    /// reread until all label posting ranges have been assigned.
    pub fn finish(self, bounds: Bounds, work: &mut BuildWork) -> io::Result<Encoded> {
        let Self {
            stream,
            labels,
            heads,
            chains,
            ..
        } = self;
        drop(chains);
        let file = stream.into_inner().map_err(|e| e.into_error())?;
        let bytes = file.metadata()?.len();
        if bytes != 4 * work.tokens as u64 {
            return Err(io::Error::other("changed token log extent"));
        }
        work.spill_bytes = bytes;
        work.labels = labels.len();
        let mut postings = vec![Extent::default(); labels.len()];
        let [mut p, mut o] = bounds.writers();
        p.reserve(labels.len());
        o.reserve(labels.len());
        let last = (work.tokens - labels.len()) as u64;
        let mut offsets = Writer::new(0, last);
        offsets.reserve(labels.len() + 1);
        let mut begin = 0;
        for (i, ([a, b], ticket)) in labels.into_iter().enumerate() {
            p.push(a);
            o.push(b);
            offsets.push((begin as usize - i) as u64);
            let end = begin + ticket.count;
            postings[ticket.ordinal as usize] = Extent { begin, end };
            begin = end;
        }
        assert_eq!(begin as usize, work.tokens);
        offsets.push(last);
        let slots = replay(file, heads, postings, work)?;
        Ok(Encoded {
            p: p.finish(),
            o: o.finish(),
            by_label: offsets.finish(),
            mapping: Map::reverse(slots.finish())?,
        })
    }
}

impl Recorder for Journal<'_> {
    const REPLAY: bool = true;

    fn expire(&mut self, key: Label, prior: u32) -> io::Result<u32> {
        let ordinal = self.register(key)?;
        self.chains.push((ordinal, prior));
        Ok(self.chains.len() as u32)
    }
    fn flush(&mut self, mut chain: u32) -> io::Result<u32> {
        let mut n = 0;
        while chain != 0 {
            let (ordinal, prior) = self.chains[chain as usize - 1];
            self.stream.write_all(&ordinal.to_le_bytes())?;
            chain = prior;
            n += 1;
        }
        Ok(n)
    }
    fn complete_rank(&mut self) {
        self.chains.clear();
    }
    fn direct(&mut self, key: Label) -> io::Result<()> {
        let ordinal = self.register(key)?;
        self.stream.write_all(&ordinal.to_le_bytes())
    }
    fn allocate(&mut self, heads: usize) {
        self.heads.resize(heads, Extent::default());
    }
    fn bind(&mut self, record: usize, first: u32, len: u32) {
        self.heads[record] = Extent {
            begin: first,
            end: first + len,
        };
    }
}

fn replay(
    file: &mut File,
    heads: Vec<Extent>,
    mut labels: Vec<Extent>,
    work: &mut BuildWork,
) -> io::Result<Scatter> {
    let tokens = work.tokens;
    #[cfg(feature = "footprint")]
    let mut tracker = super::super::traffic::Placement::new(tokens, labels.len());
    file.rewind()?;
    let mut reader = BufReader::with_capacity(WINDOW, file);
    let mut slots = Scatter::new(tokens, tokens.saturating_sub(1) as u64);
    let mut bytes = [0; 4];
    for group in heads {
        for i in group.begin..group.end {
            reader.read_exact(&mut bytes)?;
            let ordinal = u32::from_le_bytes(bytes) as usize;
            let label = labels.get_mut(ordinal).ok_or_else(mismatch)?;
            if label.begin >= label.end {
                return Err(mismatch());
            }
            #[cfg(feature = "footprint")]
            tracker.write(ordinal, label.begin as usize);
            slots.place(label.begin as usize, u64::from(i));
            label.begin += 1;
        }
    }
    if labels.iter().any(|l| l.begin != l.end) {
        return Err(mismatch());
    }
    #[cfg(feature = "footprint")]
    {
        work.replay = tracker.finish();
    }
    Ok(slots)
}
