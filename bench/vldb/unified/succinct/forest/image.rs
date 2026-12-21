//! A fixed program table precedes the ordinary B and Y payloads.
//! The outer image checksum protects trusted research artifacts.
use super::super::bits::{Bits, Matrix};
use super::super::image::{malformed, Decoder, Encoder};
use super::{Forest, Program, LIMIT};
use crate::contract::Work;
use std::io;

impl Forest {
    pub(in super::super) fn encode(&self, out: &mut Encoder) -> io::Result<()> {
        out.header(&[self.incidences as u64, self.offsets.len() as u64])?;
        out.directory(&self.offsets)?;
        for entry in &self.programs {
            out.directory(&entry.0[..1])?;
            out.payload(&entry.0[1..])?;
        }
        Ok(())
    }

    fn validate(&self, sigma: usize, subjects: usize, m: usize, matrix: &Matrix) -> io::Result<()> {
        let mut w = Work::default();
        let mut owned = vec![false; self.offsets.len()];
        let mut base = 0;
        for (c, &offset) in self.offsets.iter().enumerate() {
            let range = matrix.map(0..self.incidences, c, &mut w);
            if range.is_empty() || range.start != base || range.start as u64 != offset {
                return Err(malformed());
            }
            base = range.end;
        }
        if base != self.incidences || self.programs.len() != sigma {
            return Err(malformed());
        }
        let mut rows = 0usize;
        for entry in &self.programs {
            let core = entry.core();
            if core.step == 0
                || entry.base() != rows
                || (core.count > 0 && core.value(core.count as usize - 1) >= subjects)
            {
                return Err(malformed());
            }
            let r = if let Some(c) = entry.atom() {
                *owned.get_mut(c).ok_or_else(malformed)? = true;
                self.atom_end(c, &mut w) - self.atom_start(c, &mut w)
            } else {
                0
            };
            let length = core.count as usize;
            let n = if core.subtract {
                if r == 0 || core.before != 0 || r >= length {
                    return Err(malformed());
                }
                length - r
            } else {
                if core.before as usize > r
                    || (length == 0 && (core.before != 0 || core.first != 0 || core.step != 1))
                {
                    return Err(malformed());
                }
                length + r
            };
            if n == 0 || n > subjects {
                return Err(malformed());
            }
            rows += n;
        }
        if rows != m || !owned.iter().all(|x| *x) {
            return Err(malformed());
        }
        Ok(())
    }

    pub(in super::super) fn decode(
        reader: &mut Decoder,
        subjects: usize,
        sigma: usize,
        m: usize,
    ) -> io::Result<(Bits, Matrix, Self)> {
        let incidences = reader.number()?;
        let k = reader.number()?;
        if !(1..=LIMIT).contains(&sigma)
            || u32::try_from(m).is_err()
            || k > sigma
            || k > incidences
            || incidences > m
            || (k == 0) != (incidences == 0)
        {
            return Err(malformed());
        }
        let offsets = reader.words(k)?;
        let mut programs = Vec::with_capacity(sigma);
        for _ in 0..sigma {
            programs.push(Program([reader.word()?, reader.word()?, reader.word()?]));
        }
        let n = if incidences == 0 { 0 } else { subjects };
        let starts = Bits::decode(reader, n + incidences)?;
        if !starts.valid_starts(n) {
            return Err(malformed());
        }
        let matrix = Matrix::decode(reader, incidences, k, true)?;
        let result = Self {
            programs,
            offsets,
            incidences,
        };
        result.validate(sigma, subjects, m, &matrix)?;
        Ok((starts, matrix, result))
    }
}
