//! An empty admission is byte-for-byte D. A nonempty directory and the
//! exact base it augments share one digest. This is the isolated trial
//! format, never an RDFSNAP writer.
use super::{invalid, posting::Posting};
use crate::contract::Index;
use crate::succinct::Relation;
use sha2::{Digest, Sha256};
use std::io::{self, Write};

pub(super) const FRAME: usize = 8 + 8 + 32;
fn magic<const PACK: bool>() -> &'static [u8; 8] {
    if PACK {
        b"TLRVP001"
    } else {
        b"TLRVW001"
    }
}

struct Checked<'a> {
    stream: &'a mut dyn Write,
    digest: Sha256,
}

impl Write for Checked<'_> {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        let n = self.stream.write(bytes)?;
        self.digest.update(&bytes[..n]);
        Ok(n)
    }
    fn flush(&mut self) -> io::Result<()> {
        self.stream.flush()
    }
}

pub(super) fn write<const PACK: bool>(
    base: &Relation,
    lists: &[Posting<PACK>],
    stream: &mut dyn Write,
) -> io::Result<()> {
    if lists.is_empty() {
        return base.write(stream);
    }
    let bytes: usize = lists.iter().map(Posting::bytes).sum();
    let mut out = Checked {
        stream,
        digest: Sha256::new(),
    };
    out.write_all(magic::<PACK>())?;
    out.write_all(&(bytes as u64).to_le_bytes())?;
    for list in lists {
        list.write(&mut out)?;
    }
    base.write(&mut out)?;
    out.stream.write_all(&out.digest.finalize())
}

pub(super) fn open<const PACK: bool>(image: &[u8]) -> io::Result<(Relation, Vec<Posting<PACK>>)> {
    if !image.starts_with(magic::<PACK>()) {
        return Ok((Relation::open(image)?, Vec::new()));
    }
    let (body, digest) = image.split_last_chunk::<32>().ok_or_else(invalid)?;
    if Sha256::digest(body).as_slice() != digest {
        return Err(invalid());
    }
    let (header, body) = body.split_first_chunk::<16>().ok_or_else(invalid)?;
    let length = u64::from_le_bytes(header[8..].try_into().unwrap());
    let (mut directory, bytes) = body
        .split_at_checked(usize::try_from(length).map_err(|_| invalid())?)
        .ok_or_else(invalid)?;
    if length == 0 || length + FRAME as u64 > (bytes.len() / 25) as u64 {
        return Err(invalid());
    }
    let mut lists = Vec::new();
    while !directory.is_empty() {
        let list = Posting::<PACK>::read(&mut directory)?;
        if lists
            .last()
            .is_some_and(|prev: &Posting<PACK>| prev.key() >= list.key())
        {
            return Err(invalid());
        }
        lists.push(list);
    }
    Ok((Relation::open(bytes)?, lists))
}
