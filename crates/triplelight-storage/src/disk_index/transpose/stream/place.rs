//! The writer uses disjoint offsets in the destination itself. Only a
//! consecutive suffix of recently completed ranks can be flushed together.
//! The audit instead points those offsets into the immutable original POS.
use super::{HEADER, Inputs, Plan, READ_BYTES, Slot, Source, invalid};
use crate::disk_index::{decode_row, shared, transpose::directory_entry};
use std::{
    fs::{File, OpenOptions},
    io,
    os::unix::fs::FileExt,
    path::Path,
};

struct Runs<'a> {
    file: &'a File,
    directory: u64,
    first: u32,
    offset: u64,
    body: Vec<u8>,
    entries: Vec<u8>,
    writes: usize,
}

impl<'a> Runs<'a> {
    fn new(file: &'a File, directory: u64) -> Self {
        Self {
            file,
            directory,
            first: 0,
            offset: 0,
            writes: 0,
            body: Vec::with_capacity(READ_BYTES * 3 / 4),
            entries: Vec::with_capacity(READ_BYTES / 4),
        }
    }

    fn push(&mut self, id: u32, slot: Slot, bytes: &[u8], entry: &[u8; 36]) -> io::Result<()> {
        if self.offset + self.body.len() as u64 != slot.offset()
            || self.body.len() + bytes.len() > self.body.capacity()
            || self.entries.len() + entry.len() > self.entries.capacity()
        {
            self.flush()?;
        }
        if self.body.is_empty() {
            self.first = id;
            self.offset = slot.offset();
        }
        self.body.extend_from_slice(bytes);
        self.entries.extend_from_slice(entry);
        Ok(())
    }

    fn flush(&mut self) -> io::Result<()> {
        if !self.body.is_empty() {
            self.file.write_all_at(&self.body, HEADER + self.offset)?;
            self.file
                .write_all_at(&self.entries, self.directory + 36 * u64::from(self.first))?;
            self.writes += 2;
            self.body.clear();
            self.entries.clear();
        }
        Ok(())
    }
}

impl Plan {
    pub(super) fn write(&self, dir: &Path, input: Inputs, trace: bool) -> io::Result<[u8; 32]> {
        let file = OpenOptions::new()
            .create_new(true)
            .write(true)
            .read(true)
            .open(dir.join("pos"))?;
        file.write_all_at(&input.header, 0)?;
        let at = HEADER + self.body;
        let writes = if let Some(mut buffered) = self.writer.buffer(&self.slots, &file, at) {
            self.replay(&input, |id, slot, rows, bytes| {
                let entry = directory_entry(id, rows[rows.len() - 1], slot.crc, bytes.len() as u32);
                buffered.push(id, bytes, &entry)
            })?;
            buffered.finish(trace)?
        } else {
            let mut runs = Runs::new(&file, at);
            self.replay(&input, |id, slot, rows, bytes| {
                let entry = directory_entry(id, rows[rows.len() - 1], slot.crc, bytes.len() as u32);
                runs.push(id, slot, bytes, &entry)
            })?;
            runs.flush()?;
            if trace && std::env::var("TL_POS_COPY_TRACE").as_deref() == Ok("1") {
                let inserted = self.body + 36 * self.slots.len() as u64;
                eprintln!(
                    "pos_baseline writer=original inserted={inserted} moved=0 total={inserted}"
                );
            }
            runs.writes
        };
        self.writer.check(writes)?;
        if trace {
            eprintln!("pos_writes payload_directory={writes} header_footer=2");
        }
        let mut previous = None;
        let footer = super::super::source::directory(
            &file,
            input.header,
            at,
            self.slots.len(),
            |id, entry| {
                let last = decode_row::<3>(entry);
                let slot = self.slots[id];
                if last.iter().any(|id| id.0 == 0)
                    || previous.is_some_and(|key| key >= last)
                    || &directory_entry(id as u32, last, slot.crc, u32::from(slot.size(0))) != entry
                {
                    return Err(invalid("invalid POS output directory"));
                }
                previous = Some(last);
                Ok(())
            },
        )?;
        file.write_all_at(&footer, at + 36 * self.slots.len() as u64)?;
        file.sync_all()?;
        Ok(footer)
    }

    /// Re-encode every canonical frame even for selected references. Check
    /// exact local bytes and decoded ordered rows, not a hash of the answers.
    pub(super) fn verify(mut self, dir: &Path, input: Inputs) -> io::Result<()> {
        let pos =
            Source::open(&dir.join("pos"))?.ok_or_else(|| invalid("independent POS required"))?;
        pos.canonical(input.osp.rows(), self.local)?;
        let mut offset = 0;
        for slot in &mut self.slots {
            slot.place(offset);
            offset += u64::from(slot.local());
        }
        let mut decoded = Vec::new();
        let mut checked = 0;
        let mut references = 0_u64;
        let mut donor = 0;
        self.replay(&input, |id, slot, rows, bytes| {
            let encoded;
            let local = if bytes.len() == shared::REFERENCE {
                input.osp.verify_donor(bytes, rows, &mut decoded)?;
                references += 1;
                donor += shared::donor_work(bytes, rows.len()).0 as u64;
                encoded = input.version.encode(rows)?;
                &encoded
            } else {
                bytes
            };
            if local.len() != usize::from(slot.local()) {
                return Err(invalid("independent POS recompression changed length"));
            }
            pos.compare(id, slot.offset(), rows, local, &mut decoded)?;
            checked += rows.len() as u64;
            Ok(())
        })?;
        if checked != input.osp.rows() {
            return Err(invalid("incomplete POS verification"));
        }
        eprintln!(
            "pos_verified rows={checked} references={references} donor={donor} payload={} blocks={}",
            self.local,
            self.slots.len()
        );
        Ok(())
    }
}
