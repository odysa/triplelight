//! Read headerless little-endian triples, preserving short reads
//! across pipe boundaries and rejecting any incomplete last record.
use crate::{
    contract::{Order, Triple, Work},
    radical::stair::{PointIndex, Sweep},
};
use std::{
    fs::File,
    io::{self, BufRead, BufReader, Read},
};

pub(super) struct Source {
    input: BufReader<Box<dyn Read>>,
    fields: Order,
}

fn bad(detail: &'static str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, detail)
}
impl Source {
    pub fn open(name: &str, fields: Order) -> io::Result<Self> {
        let file: Box<dyn Read> = if name == "-" {
            Box::new(io::stdin().lock())
        } else {
            Box::new(File::open(name)?)
        };
        Ok(Self::new(file, fields))
    }
    pub fn new(input: Box<dyn Read>, fields: Order) -> Self {
        Self {
            input: BufReader::with_capacity(24 * 4096, input),
            fields,
        }
    }
    pub fn compare(&mut self, db: &PointIndex, order: Order) -> io::Result<Work> {
        self.verify(order, |sink| db.scan(order, sink))
    }
    pub fn sweep(&mut self, db: &PointIndex, order: Order) -> io::Result<(Work, Sweep)> {
        self.verify(order, |sink| db.sweep(order, sink))
    }
    fn verify<T>(
        &mut self,
        order: Order,
        scan: impl FnOnce(&mut dyn FnMut(Triple) -> io::Result<()>) -> io::Result<T>,
    ) -> io::Result<T> {
        let mut previous = None;
        let work = scan(&mut |row| {
            let source = self
                .next()
                .transpose()?
                .ok_or_else(|| bad("missing reference row"))?;
            if source != row {
                return Err(bad("different reference row"));
            }
            let key = order.map(|a| source[a]);
            if previous.is_some_and(|k| k >= key) {
                return Err(bad("non-increasing reference"));
            }
            previous = Some(key);
            Ok(())
        })?;
        if self.next().transpose()?.is_some() {
            return Err(bad("extra reference row"));
        }
        Ok(work)
    }
}

impl Iterator for Source {
    type Item = io::Result<Triple>;
    fn next(&mut self) -> Option<Self::Item> {
        let data = loop {
            match self.input.fill_buf() {
                Ok([]) => return None,
                Ok(data) => break data,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Some(Err(e)),
            }
        };
        let mut record = [0; 24];
        if data.len() >= 24 {
            record.copy_from_slice(&data[..24]);
            self.input.consume(24);
        } else if let Err(e) = self.input.read_exact(&mut record) {
            return Some(Err(e));
        }
        let mut row = [0; 3];
        for (field, chunk) in self.fields.into_iter().zip(record.chunks_exact(8)) {
            row[field] = u64::from_le_bytes(chunk.try_into().unwrap());
        }
        Some(Ok(row))
    }
}
