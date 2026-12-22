//! Fixed version, little endian. A sparse table encodes dimensionality
//! as [nonempty tile count,0,0]. All other images contain dense axes.
use super::{geometry::Geometry, invalid, tiles::Tiles, Relation};
use crate::contract::Size;
use std::io::{self, Write};

const SIGNATURE: &[u8; 8] = b"TLAR0001";

fn vec64(input: &mut &[u8], n: usize) -> io::Result<Vec<u64>> {
    if n > input.len() / 8 {
        return Err(invalid());
    }
    let (data, rest) = input.split_at(n * 8);
    *input = rest;
    Ok(data
        .chunks_exact(8)
        .map(|s| u64::from_le_bytes(s.try_into().unwrap()))
        .collect())
}

fn write_column(out: &mut dyn Write, items: &[u64]) -> io::Result<()> {
    for value in items {
        out.write_all(&value.to_le_bytes())?;
    }
    Ok(())
}

impl Relation {
    pub(super) fn footprint(&self) -> Size {
        let [_, pages, fences] = self.tiles.totals();
        // A multi-page fence stores a complete six-byte low key.
        // Charge the duplicated page endpoint even though the reader
        // only uses it to navigate, never as a source of answers.
        let endpoints = Tiles::duplicated_keys(fences);
        Size {
            payload: self.geometry.payload() + self.tiles.body.len() as u64 - fences - pages,
            navigation: fences - endpoints
                + 8 * (self.tiles.sizes.len() + self.tiles.offsets.len()) as u64,
            replicas: endpoints,
            framing: 48 + pages,
        }
    }
    pub(super) fn encode(&self, out: &mut dyn Write) -> io::Result<()> {
        out.write_all(SIGNATURE)?;
        let dims = match &self.geometry {
            Geometry::Dense(keys) => keys.each_ref().map(|v| v.len() as u64),
            Geometry::Sparse(tiles) => [tiles.len() as u64, 0, 0],
        };
        write_column(
            out,
            &[
                self.rows,
                dims[0],
                dims[1],
                dims[2],
                self.tiles.body.len() as u64,
            ],
        )?;
        match &self.geometry {
            Geometry::Dense(keys) => {
                for column in keys {
                    write_column(out, column)?;
                }
            }
            Geometry::Sparse(tiles) => {
                for key in tiles {
                    write_column(out, key)?;
                }
            }
        }
        write_column(out, &self.tiles.sizes)?;
        write_column(out, &self.tiles.offsets)?;
        out.write_all(&self.tiles.body)
    }
    pub(super) fn decode(mut input: &[u8]) -> io::Result<Self> {
        if usize::BITS != 64 || !input.starts_with(SIGNATURE) {
            return Err(invalid());
        }
        input = &input[8..];
        let info = vec64(&mut input, 5)?;
        let (rows, len) = (info[0], info[4] as usize);
        let dims = [info[1] as usize, info[2] as usize, info[3] as usize];
        if len > input.len() || rows > len as u64 {
            return Err(invalid());
        }
        let geometry = if dims[0] > 0 && dims[1] == 0 && dims[2] == 0 {
            let words = vec64(&mut input, dims[0].checked_mul(3).ok_or_else(invalid)?)?;
            Geometry::Sparse(
                words
                    .chunks_exact(3)
                    .map(|v| v.try_into().unwrap())
                    .collect(),
            )
        } else {
            Geometry::Dense([
                vec64(&mut input, dims[0])?,
                vec64(&mut input, dims[1])?,
                vec64(&mut input, dims[2])?,
            ])
        };
        if !geometry.validate() {
            return Err(invalid());
        }
        let t = geometry.count();
        let sizes = vec64(&mut input, t)?;
        let offsets = vec64(&mut input, t + 1)?;
        if len != input.len()
            || sizes.iter().copied().try_fold(0u64, u64::checked_add) != Some(rows)
        {
            return Err(invalid());
        }
        let tiles = Tiles {
            sizes,
            offsets,
            body: input.to_vec(),
        };
        tiles.validate()?;
        Ok(Relation {
            geometry,
            tiles,
            rows,
        })
    }
}
