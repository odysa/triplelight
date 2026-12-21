//! A page of sorted canonical terms and their original source codes.
//! A length below 255 costs one byte. Longer lengths cost five. The
//! first text is absolute so every page can be checked independently.
use crate::{base_format::MAX_TERM, block_codec::crc32c, external_build::bad};
use std::io::{self, Read, Write};

const TARGET: usize = 128 << 10;
const EXTRA: usize = 14; // Two long lengths and a source code.

pub(super) fn capacity(longest: usize) -> usize {
    TARGET + EXTRA + longest
}

fn common(a: &[u8], b: &[u8]) -> usize {
    let n = a.len().min(b.len());
    let mut i = 0;
    while i + 8 <= n {
        let x = u64::from_le_bytes(a[i..i + 8].try_into().unwrap());
        let y = u64::from_le_bytes(b[i..i + 8].try_into().unwrap());
        if x != y {
            return i + (x ^ y).trailing_zeros() as usize / 8;
        }
        i += 8;
    }
    while i < n && a[i] == b[i] {
        i += 1;
    }
    i
}

fn length(page: &mut Vec<u8>, n: usize) {
    page.push(n.min(255) as u8);
    if n >= 255 {
        page.extend_from_slice(&(n as u32).to_le_bytes());
    }
}

pub(super) fn push(page: &mut Vec<u8>, code: u32, previous: &[u8], text: &[u8]) -> bool {
    let prefix = if page.is_empty() {
        0
    } else {
        common(previous, text)
    };
    page.extend_from_slice(&code.to_le_bytes());
    length(page, prefix);
    length(page, text.len() - prefix);
    page.extend_from_slice(&text[prefix..]);
    page.len() >= TARGET
}

pub(super) fn flush(page: &mut Vec<u8>, out: &mut impl Write) -> io::Result<u64> {
    if page.is_empty() {
        return Ok(0);
    }
    let len = page.len();
    out.write_all(&(len as u32).to_le_bytes())?;
    out.write_all(&crc32c(page).to_le_bytes())?;
    out.write_all(page)?;
    page.clear();
    Ok(len as u64 + 8)
}

pub(super) fn load(input: &mut impl Read, page: &mut Vec<u8>, longest: usize) -> io::Result<()> {
    let mut header = [0; 8];
    input.read_exact(&mut header)?;
    let length = u32::from_le_bytes(header[..4].try_into().unwrap()) as usize;
    let checksum = u32::from_le_bytes(header[4..].try_into().unwrap());
    if !(6..=capacity(longest)).contains(&length) {
        return Err(bad("invalid term page length"));
    }
    page.resize(length, 0);
    input.read_exact(page)?;
    if crc32c(page) != checksum {
        return Err(bad("term page checksum mismatch"));
    }
    Ok(())
}

fn word(input: &mut &[u8]) -> io::Result<u32> {
    let (bytes, rest) = input
        .split_first_chunk::<4>()
        .ok_or_else(|| bad("missing term page word"))?;
    *input = rest;
    Ok(u32::from_le_bytes(*bytes))
}

fn size(input: &mut &[u8]) -> io::Result<usize> {
    let (&len, rest) = input
        .split_first()
        .ok_or_else(|| bad("missing term length"))?;
    *input = rest;
    if len < 255 {
        return Ok(len.into());
    }
    let len = word(input)? as usize;
    if !(255..=MAX_TERM).contains(&len) {
        return Err(bad("invalid extended term length"));
    }
    Ok(len)
}

pub(super) fn next(
    input: &mut &[u8],
    text: &mut Vec<u8>,
    first: bool,
    longest: usize,
) -> io::Result<u32> {
    let code = word(input)?;
    let prefix = size(input)?;
    let suffix = size(input)?;
    if prefix > text.len() || (first && prefix != 0) || !(1..=longest).contains(&(prefix + suffix))
    {
        return Err(bad("invalid term prefix or suffix"));
    }
    let (tail, rest) = input
        .split_at_checked(suffix)
        .ok_or_else(|| bad("truncated term suffix"))?;
    if &text[prefix..] > tail {
        return Err(bad("unordered term run"));
    }
    text.truncate(prefix);
    text.extend_from_slice(tail);
    *input = rest;
    Ok(code)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn term_pages_cross_short_and_long_lengths_with_binary_utf8_prefixes() {
        let mut page = Vec::new();
        let mut words = vec![
            b"one".to_vec(),
            b"one".to_vec(),
            b"two".to_vec(),
            "人".as_bytes().to_vec(),
            "仁".as_bytes().to_vec(),
        ];
        for len in [1, 7, 8, 9, 254, 255, 256, 512, TARGET] {
            words.push(vec![b'a'; len]);
        }
        words.sort();
        let mut previous = &[][..];
        for (i, text) in words.iter().enumerate() {
            push(&mut page, i as u32, previous, text);
            previous = text;
        }
        let mut bytes = Vec::new();
        assert_eq!(flush(&mut page, &mut bytes).unwrap(), bytes.len() as u64);
        let mut restored = Vec::new();
        load(&mut &bytes[..], &mut page, TARGET).unwrap();
        let mut rest = page.as_slice();
        for (i, expected) in words.iter().enumerate() {
            assert_eq!(
                next(&mut rest, &mut restored, i == 0, TARGET).unwrap() as usize,
                i
            );
            assert_eq!(&restored, expected);
        }
        assert!(rest.is_empty());
        for i in [0, 3, 6, 9, bytes.len() - 1] {
            bytes[i] ^= 1;
            assert!(load(&mut &bytes[..], &mut page, TARGET).is_err());
            bytes[i] ^= 1;
        }
    }

    #[test]
    fn malformed_records_do_not_escape_the_page() {
        for buf in [
            &[0, 0, 0, 0, 255, 1, 0, 0, 0, 0][..],
            &[0, 0, 0, 0, 1, 0],
            &[0, 0, 0, 0, 0, 0],
            &[0, 0, 0, 0, 0, 2, 1],
            &[0, 0, 0, 0, 0, 1, b'a'],
        ] {
            let mut text = b"bad".to_vec();
            assert!(next(&mut &buf[..], &mut text, true, 12).is_err());
        }
    }
}
