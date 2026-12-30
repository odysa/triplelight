//! The alternate directory has the same 32-byte records as TLSEG001.
//! Accept only local, authenticated files. Reuse checked source windows.
use super::{Axes, Column, IMAGE, Relation, Table, Window, check, header};
use std::{
    io::{self, BufReader, Read, Write},
    path::Path,
};
pub(crate) const HELD: u64 = u64::from_le_bytes(*b"TLHELD01");
const TAG: u64 = 0xa7;

pub(crate) enum Frame {
    Stock(Relation),
    Radix(Axes, Vec<u8>),
}
impl Table {
    pub(crate) fn alternate(path: &Path) -> io::Result<Self> {
        Self::open_kind(path, true)
    }
    pub(crate) fn dimensions(&self, i: usize) -> (usize, usize) {
        let e = &self.entries[i];
        (e.rows as usize, e.bytes as usize)
    }
    fn copy(
        &self,
        i: usize,
        off: usize,
        n: usize,
        dest: &mut impl Write,
        buf: &mut [u8],
    ) -> io::Result<()> {
        let e = &self.entries[i];
        check(off + n <= e.bytes as usize, "copy beyond predicate")?;
        let pos = e.offset + off as u64;
        let mut source = Window {
            table: self,
            at: pos,
            end: pos + n as u64,
        };
        while source.at < source.end {
            let got = source.read(buf)?;
            check(got != 0, "short predicate")?;
            dest.write_all(&buf[..got])?;
        }
        Ok(())
    }
    pub(crate) fn splice(
        &self,
        i: usize,
        r: &Relation,
        packet: &[u8],
        out: &mut impl Write,
        buf: &mut [u8],
    ) -> io::Result<usize> {
        self.check_file()?;
        let (_, original) = self.dimensions(i);
        let a = &r.axes;
        let [f, v] = r.columns_size();
        check(
            original == 128 + a.bytes() + f + v,
            "noncanonical singleton directory",
        )?;
        let size = if packet.is_empty() {
            self.copy(i, 0, original, out, buf)?;
            original
        } else {
            check(
                packet.len().is_multiple_of(8) && packet.len() < f + v,
                "candidate is not smaller",
            )?;
            let mode = ((packet.len() as u64) << 8) | TAG;
            self.copy(i, 0, 48, out, buf)?;
            out.write_all(&mode.to_le_bytes())?;
            let end_s = 56 + a.subjects.bytes();
            self.copy(i, 56, end_s - 56, out, buf)?;
            out.write_all(packet)?;
            self.copy(i, end_s + f, a.ends.bytes(), out, buf)?;
            let start_o = end_s + f + a.ends.bytes() + v;
            self.copy(i, start_o, original - start_o, out, buf)?;
            original - f - v + packet.len()
        };
        self.check_file()?;
        Ok(size)
    }
    pub(crate) fn read_frame(&self, i: usize) -> io::Result<Frame> {
        self.check_file()?;
        let e = &self.entries[i];
        let part = Window {
            table: self,
            at: e.offset,
            end: e.offset + e.bytes,
        };
        let mut input =
            BufReader::with_capacity((64 << 10).min(e.bytes as usize), part).take(e.bytes);
        let [magic, parts, n, p, rows, groups, mode] = header(&mut input)?;
        check(
            magic == IMAGE
                && parts == 1
                && n == e.rows
                && n == rows
                && e.id == p
                && (1..=n).contains(&groups),
            "bad predicate header",
        )?;
        let (n, g) = (n as usize, groups as usize);
        let frame = if mode == 3 {
            Frame::Stock(Relation::columns(&mut input, n, g)?)
        } else {
            let len = (mode >> 8) as usize;
            let subjects = Column::read(&mut input, n, false)?;
            check(
                mode & 255 == TAG
                    && len >= 16
                    && len.is_multiple_of(8)
                    && len as u64 <= input.limit(),
                "bad radix extent",
            )?;
            let mut packet = vec![0; len];
            input.read_exact(&mut packet)?;
            check(
                packet[8..12] == 2u32.to_le_bytes(),
                "expected two-bit packet",
            )?;
            let ends = Column::read(&mut input, g, false)?;
            let objects = Column::read(&mut input, g, false)?;
            let axes = Axes {
                subjects,
                ends,
                objects,
            };
            axes.verify()?;
            check(
                Column::read(&mut input, g, false)?.identity(0)
                    && Column::read(&mut input, g, false)?.identity(1)
                    && Column::read(&mut input, 0, false)?.n == 0,
                "bad singleton memberships",
            )?;
            check(
                e.bytes as usize == 128 + axes.bytes() + len,
                "alternate length",
            )?;
            Frame::Radix(axes, packet)
        };
        check(input.limit() == 0, "trailing frame data")?;
        self.check_file()?;
        Ok(frame)
    }
}
