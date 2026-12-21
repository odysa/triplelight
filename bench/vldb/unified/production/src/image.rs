//! Dictionary-external envelope for the unchanged on-disk permutation files.
//! Six fixed positions replace filenames. Never unpack caller-provided paths.
use crate::contract::Size;
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, BufReader, Read, Seek, SeekFrom, Write},
    os::unix::fs::DirBuilderExt,
    path::{Path, PathBuf},
    sync::atomic::{AtomicU64, Ordering},
};

pub(crate) const FILES: [&str; 6] = ["spo", "sop", "pso", "pos", "osp", "ops"];
const HEADER: usize = 64;
const FRAMING: u64 = HEADER as u64 + 32;
const REFERENCE: u64 = 22;

pub(crate) fn invalid(reason: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, reason)
}

pub(crate) fn kept(mode: u8, rank: usize) -> bool {
    mode == b'B' || !matches!(rank, 1 | 5)
}

pub(crate) struct Scratch(PathBuf);
impl Scratch {
    pub(crate) fn new() -> io::Result<Self> {
        static NONCE: AtomicU64 = AtomicU64::new(0);
        let base = std::env::temp_dir();
        loop {
            let id = NONCE.fetch_add(1, Ordering::Relaxed);
            let dir = base.join(format!("tl-abc-{}-{id}", std::process::id()));
            match fs::DirBuilder::new().mode(0o700).create(&dir) {
                Ok(()) => return Ok(Self(dir)),
                Err(err) if err.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(err) => return Err(err),
            }
        }
    }

    pub(crate) fn root(&self) -> &Path {
        &self.0
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        if let Err(err) = fs::remove_dir_all(&self.0) {
            eprintln!(
                "unified scratch cleanup failed for {} ({err})",
                self.0.display()
            );
        }
    }
}

/// Count disjoint physical bytes. Only SPO's data area is canonical payload.
/// Every reference occupies local navigation bytes. Its donors stay in OSP.
pub(crate) struct Inventory {
    pub(crate) lengths: [u64; 6],
    pub(crate) totals: Size,
    pub(crate) rows: u64,
    pub(crate) shared: bool,
    pub(crate) references: u64,
    pub(crate) adaptive: bool,
}

fn u64le(bytes: &[u8]) -> u64 {
    u64::from_le_bytes(bytes.try_into().unwrap())
}

impl Inventory {
    pub(crate) fn inspect(root: &Path, mode: u8) -> io::Result<Self> {
        let mut inventory = Self {
            lengths: [0; 6],
            totals: Size::default(),
            rows: 0,
            shared: false,
            references: 0,
            adaptive: false,
        };
        for (i, name) in FILES.iter().enumerate() {
            let path = root.join(name);
            if !kept(mode, i) {
                if path.try_exists()? {
                    return Err(invalid("extra order in four-order base"));
                }
                continue;
            }
            let mut file = File::open(path)?;
            let bytes = file.metadata()?.len();
            let mut header = [0; 24];
            file.read_exact(&mut header)?;
            let shared = matches!(&header[..8], b"RDFPOS01" | b"RDFPOS02");
            let adaptive = matches!(&header[..8], b"RDFIDX06" | b"RDFPOS02");
            if !(shared || matches!(&header[..8], b"RDFIDX05" | b"RDFIDX06"))
                || shared && (mode != b'C' || i != 3)
                || adaptive && mode != b'C'
                || u64le(&header[16..]) != 256
            {
                return Err(invalid("unexpected physical index format"));
            }
            let rows = u64le(&header[8..16]);
            if i == 0 {
                inventory.rows = rows;
                inventory.adaptive = adaptive;
            } else if rows != inventory.rows || adaptive != inventory.adaptive {
                return Err(invalid("inconsistent permutation family"));
            }
            let blocks = rows.div_ceil(256);
            let directory = 36 * blocks;
            let mut body = bytes
                .checked_sub(56 + directory)
                .ok_or_else(|| invalid("truncated compressed index"))?;
            inventory.lengths[i] = bytes;
            inventory.totals.framing += 56;
            inventory.totals.navigation += directory;
            if shared {
                inventory.shared = true;
                file.seek(SeekFrom::Start(24 + body))?;
                let mut bounds = BufReader::new(file);
                let mut entry = [0u8; 36];
                for _ in 0..blocks {
                    bounds.read_exact(&mut entry)?;
                    let n = u32::from_le_bytes(entry[28..32].try_into().unwrap());
                    inventory.references += u64::from(u64::from(n) == REFERENCE);
                }
                let words = REFERENCE * inventory.references;
                body = body
                    .checked_sub(words)
                    .ok_or_else(|| invalid("short POS payload"))?;
                inventory.totals.navigation += words;
            }
            if i == 0 {
                inventory.totals.payload = body
            } else {
                inventory.totals.replicas += body
            }
        }
        Ok(inventory)
    }

    pub(crate) fn bundle(&self) -> Size {
        Size {
            framing: self.totals.framing + FRAMING,
            ..self.totals
        }
    }

    pub(crate) fn write(
        &self,
        root: &Path,
        mode: u8,
        hole: u64,
        out: &mut dyn Write,
    ) -> io::Result<()> {
        let mut header = [0u8; HEADER];
        header[..7].copy_from_slice(b"TLABC01");
        header[7] = mode;
        header[8..16].copy_from_slice(&hole.to_le_bytes());
        for (slot, length) in header[16..]
            .as_chunks_mut::<8>()
            .0
            .iter_mut()
            .zip(self.lengths)
        {
            slot.copy_from_slice(&length.to_le_bytes());
        }
        out.write_all(&header)?;
        out.write_all(&Sha256::digest(header))?;
        for (length, name) in self.lengths.into_iter().zip(FILES) {
            if length != 0 && io::copy(&mut File::open(root.join(name))?, out)? != length {
                return Err(invalid("physical index length changed while writing image"));
            }
        }
        Ok(())
    }
}

pub(crate) fn restore(mut bytes: &[u8], mode: u8) -> io::Result<(Scratch, u64)> {
    let mut header = [0; HEADER];
    let mut check = [0; 32];
    bytes.read_exact(&mut header)?;
    bytes.read_exact(&mut check)?;
    if &header[..7] != b"TLABC01" || header[7] != mode || Sha256::digest(header)[..] != check {
        return Err(invalid("bad permutation image header"));
    }
    let root = Scratch::new()?;
    for (i, field) in header[16..].as_chunks::<8>().0.iter().enumerate() {
        let length = usize::try_from(u64le(field)).map_err(|_| invalid("oversized order"))?;
        if (length != 0) != kept(mode, i) || length > bytes.len() {
            return Err(invalid("invalid order size"));
        }
        if length != 0 {
            let (part, remaining) = bytes.split_at(length);
            File::create_new(root.root().join(FILES[i]))?.write_all(part)?;
            bytes = remaining;
        }
    }
    if !bytes.is_empty() {
        return Err(invalid("trailing permutation image data"));
    }
    Ok((root, u64le(&header[8..16])))
}
