//! Independent, versioned image with disjoint byte accounts. The checksum
//! is a corruption detector for an experimental local file.
use crate::contract::Size;
use std::io::{self, Write};

const MAGIC: &[u8] = b"TLTILE01";
const FRAGMENTS: &[u8] = b"TLTILE02";
const ROUTED: &[u8] = b"TLTILE03";
const INITIAL: u64 = 0xcbf29ce484222325;

fn hash(mut h: u64, bytes: &[u8]) -> u64 {
    for &b in bytes {
        h = (h ^ u64::from(b)).wrapping_mul(0x100000001b3);
    }
    h
}

pub(super) fn guard(ok: bool) -> io::Result<()> {
    if ok {
        Ok(())
    } else {
        Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "invalid tile image",
        ))
    }
}

#[derive(Clone, Copy)]
pub(super) enum Field {
    Data,
    Index,
    Copy,
    Frame,
}

pub(super) struct Sink<'a> {
    dest: Option<&'a mut dyn Write>,
    sum: u64,
    pub(super) bytes: Size,
}

impl<'a> Sink<'a> {
    pub(super) fn new(dest: Option<&'a mut dyn Write>) -> io::Result<Self> {
        Self::start(dest, false, false)
    }

    pub(super) fn start(
        dest: Option<&'a mut dyn Write>,
        fragmented: bool,
        routed: bool,
    ) -> io::Result<Self> {
        let mut sink = Self {
            dest,
            sum: INITIAL,
            bytes: Size::default(),
        };
        sink.put(
            if routed {
                ROUTED
            } else if fragmented {
                FRAGMENTS
            } else {
                MAGIC
            },
            Field::Frame,
        )?;
        Ok(sink)
    }

    pub(super) fn put(&mut self, data: &[u8], role: Field) -> io::Result<()> {
        if let Some(out) = self.dest.as_mut() {
            self.sum = hash(self.sum, data);
            out.write_all(data)?;
        }
        match role {
            Field::Data => self.bytes.payload += data.len() as u64,
            Field::Index => self.bytes.navigation += data.len() as u64,
            Field::Copy => self.bytes.replicas += data.len() as u64,
            Field::Frame => self.bytes.framing += data.len() as u64,
        }
        Ok(())
    }

    pub(super) fn u32(&mut self, v: usize) -> io::Result<()> {
        self.put(
            &u32::try_from(v)
                .expect("local dimension exceeds u32")
                .to_le_bytes(),
            Field::Frame,
        )
    }

    pub(super) fn finish(mut self) -> io::Result<Size> {
        self.put(&self.sum.to_le_bytes(), Field::Frame)?;
        Ok(self.bytes)
    }
}

pub(super) struct Input<'a>(&'a [u8]);

impl<'a> Input<'a> {
    pub(super) fn new(bytes: &'a [u8]) -> io::Result<(Self, bool, bool)> {
        let routed = bytes.starts_with(ROUTED);
        let fragmented = routed || bytes.starts_with(FRAGMENTS);
        guard(bytes.len() >= MAGIC.len() + 8 && (fragmented || bytes.starts_with(MAGIC)))?;
        let (data, checksum) = bytes.split_at(bytes.len() - 8);
        guard(hash(INITIAL, data).to_le_bytes() == checksum)?;
        Ok((Self(&data[MAGIC.len()..]), fragmented, routed))
    }

    pub(super) fn take(&mut self, n: usize) -> io::Result<&'a [u8]> {
        guard(n <= self.0.len())?;
        let (head, tail) = self.0.split_at(n);
        self.0 = tail;
        Ok(head)
    }

    pub(super) fn u8(&mut self) -> io::Result<u8> {
        Ok(self.take(1)?[0])
    }

    pub(super) fn u32(&mut self) -> io::Result<usize> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap()) as usize)
    }

    pub(super) fn u64(&mut self) -> io::Result<u64> {
        Ok(u64::from_le_bytes(self.take(8)?.try_into().unwrap()))
    }

    pub(super) fn finish(self) -> io::Result<()> {
        guard(self.0.is_empty())
    }
}
