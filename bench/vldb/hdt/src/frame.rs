//! HDT section headers carry CRC8 over the original wire bytes. The
//! payload has a separate little-endian CRC32C after the last byte.
use super::bad;
use crc::{CRC_8_SMBUS, CRC_32_ISCSI, Crc, Digest, Table};
use hdt::containers::vbyte::read_vbyte;
use std::io::{self, BufRead, Read};

const HEADER: Crc<u8> = Crc::<u8>::new(&CRC_8_SMBUS);
const BODY: Crc<u32, Table<16>> = Crc::<u32, Table<16>>::new(&CRC_32_ISCSI);

pub(super) fn header<const N: usize, const M: usize>(
    reader: &mut impl BufRead,
) -> io::Result<([u8; N], [usize; M])> {
    let mut prefix = [0; N];
    reader.read_exact(&mut prefix)?;
    let mut crc = HEADER.digest();
    crc.update(&prefix);
    let mut fields = [0; M];
    for field in &mut fields {
        let (value, raw) = read_vbyte(reader)?;
        *field = value;
        crc.update(&raw);
    }
    let mut checksum = [0];
    reader.read_exact(&mut checksum)?;
    if crc.finalize() != checksum[0] {
        return Err(bad("invalid HDT header checksum"));
    }
    Ok((prefix, fields))
}

pub(super) struct Payload(Digest<'static, u32, Table<16>>);

impl Payload {
    pub(super) fn new() -> Self {
        Self(BODY.digest())
    }

    pub(super) fn read(&mut self, reader: &mut impl Read, bytes: &mut [u8]) -> io::Result<()> {
        reader.read_exact(bytes)?;
        self.0.update(bytes);
        Ok(())
    }

    pub(super) fn verify(&self, reader: &mut impl Read) -> io::Result<()> {
        let mut checksum = [0; 4];
        reader.read_exact(&mut checksum)?;
        if self.0.clone().finalize() != u32::from_le_bytes(checksum) {
            return Err(bad("invalid HDT payload checksum"));
        }
        Ok(())
    }
}
