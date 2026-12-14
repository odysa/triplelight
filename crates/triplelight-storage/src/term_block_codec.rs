//! Front-coded RDF term blocks. Block payloads are checksummed by the caller.
use crate::model::TermId;
use triplelight_rdf::Term;
use std::io::{self, ErrorKind};
use super::base_format::MAX_TERM;
const MAX_BLOCK: usize = MAX_TERM + 8192;
fn bad(s: &'static str) -> io::Error {
    io::Error::new(ErrorKind::InvalidData, s)
}
fn put_varint(out: &mut Vec<u8>, mut v: u64) {
    while v >= 0x80 { out.push(v as u8 | 0x80); v >>= 7 }
    out.push(v as u8);
}
fn get_varint(data: &[u8], pos: &mut usize) -> io::Result<u64> {
    let mut v = 0u64;
    for shift in (0..64).step_by(7) {
        let b = *data.get(*pos).ok_or_else(|| bad("truncated term header"))?;
        *pos += 1;
        if shift == 63 && b > 1 { return Err(bad("varint overflow")) }
        v |= u64::from(b & 0x7f) << shift;
        if b & 0x80 == 0 {
            // One canonical encoding per value: no trailing zero groups.
            if b == 0 && shift > 0 { return Err(bad("noncanonical varint")) }
            return Ok(v);
        }
    }
    Err(bad("varint overflow"))
}

/// Encode at most 256 ID/term pairs. The caller determines and validates order.
///
/// `lean` (`RDFDID03`, #105): each entry is `varint(ID - previous ID)` (the block's first entry: `varint(ID)`), then
/// `varint(prefix)`, `varint(suffix length)` and the suffix bytes. IDs ascend within a block, and 99.6% of entries are
/// the previous ID + 1, so the framing is usually 3 bytes instead of 16. Otherwise (`RDFDID01`/`RDFDID02`): an 8-byte
/// ID and two 4-byte lengths.
pub(super) fn encode(entries: &[(TermId, Term)], lean: bool) -> io::Result<Vec<u8>> {
    let texts: Vec<(u64, String)> = entries.iter().map(|(id, term)| (id.0, term.to_string())).collect();
    encode_texts(&texts, lean)
}
/// `encode` over the canonical texts themselves (the unified conversion already holds them as bytes; it need not parse
/// each term and print it back). Identical output for the same IDs and texts.
pub(super) fn encode_texts<S: AsRef<[u8]>>(entries: &[(u64, S)], lean: bool) -> io::Result<Vec<u8>> {
    if entries.is_empty() || entries.len() > 256 {
        return Err(bad("invalid term block count"));
    }
    let mut result = Vec::new();
    result.extend_from_slice(&(entries.len() as u16).to_le_bytes());
    let mut previous = Vec::new();
    let mut previous_id: Option<u64> = None;
    for (id, text) in entries {
        let id = TermId(*id);
        if id.0 == 0 {
            return Err(bad("zero term ID"));
        }
        let text = text.as_ref();
        if text.len() > MAX_TERM {
            return Err(bad("term too large"));
        }
        let prefix = text
            .iter()
            .zip(&previous)
            .take_while(|(a, b)| a == b)
            .count();
        let suffix = &text[prefix..];
        if lean {
            let delta = match previous_id {
                None => id.0,
                Some(p) => id.0.checked_sub(p).filter(|d| *d > 0).ok_or_else(|| bad("term IDs not ascending in a block"))?,
            };
            put_varint(&mut result, delta);
            put_varint(&mut result, prefix as u64);
            put_varint(&mut result, suffix.len() as u64);
        } else {
            result.extend_from_slice(&id.0.to_le_bytes());
            result.extend_from_slice(&(prefix as u32).to_le_bytes());
            result.extend_from_slice(&(suffix.len() as u32).to_le_bytes());
        }
        previous_id = Some(id.0);
        result.extend_from_slice(suffix);
        if result.len() > MAX_BLOCK {
            return Err(bad("term block too large"));
        }
        previous.clear();
        previous.extend_from_slice(text);
    }
    Ok(result)
}
/// Strictly decode a complete bounded block; no unchecked parsing of disk bytes. `lean` as for `encode`.
///
/// `canonical`: also require every term to re-serialize to exactly its stored text. That re-serializes all 256 terms
/// of a block, so the read path (block-cache misses) skips it: the block's SHA-256 and the parse already reject
/// corruption, and the text was canonical when the build wrote it. `verify` (`check_text_order`) runs it on every
/// block. If a store's text were ever noncanonical (an old or buggy writer), the read path would still decode it, but
/// lookups of a term's canonical form could miss its ID; that is why `verify` refuses such a store.
pub(super) fn decode(data: &[u8], lean: bool, canonical: bool) -> io::Result<Vec<(TermId, Term)>> {
    let mut result = Vec::new();
    walk(data, lean, &mut |id, strval| {
        let term: Term = strval.parse().map_err(|_| bad("invalid RDF term"))?;
        if canonical && term.to_string() != strval {
            return Err(bad("noncanonical RDF term"));
        }
        result.push((id, term));
        Ok(())
    })?;
    Ok(result)
}
/// A block's entry count and the total length of its rebuilt term texts (prefix plus suffix of every entry), read
/// from the framing alone (no text rebuilt, no term parsed), with `walk`'s bounds checks. `lean` as for `walk`.
pub(super) fn text_len(data: &[u8], lean: bool) -> io::Result<(usize, usize)> {
    let count = count(data)?;
    let mut pos = 2usize;
    let mut total = 0usize;
    for _ in 0..count {
        let (prefix, suffix, header) = if lean {
            let mut p = pos;
            get_varint(data, &mut p)?;
            let prefix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            let suffix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            (prefix, suffix, p)
        } else {
            let header = pos.checked_add(16).filter(|v| *v <= data.len()).ok_or_else(|| bad("truncated term header"))?;
            let prefix = u32::from_le_bytes(data[pos + 8..pos + 12].try_into().unwrap()) as usize;
            let suffix = u32::from_le_bytes(data[pos + 12..header].try_into().unwrap()) as usize;
            (prefix, suffix, header)
        };
        let len = prefix.checked_add(suffix).filter(|v| *v <= MAX_TERM).ok_or_else(|| bad("term too large"))?;
        total = total.saturating_add(len);
        pos = header.checked_add(suffix).filter(|v| *v <= data.len()).ok_or_else(|| bad("truncated term suffix"))?;
    }
    Ok((count, total))
}
/// The entry count a block's header declares, checked as `walk` checks it.
pub(super) fn count(data: &[u8]) -> io::Result<usize> {
    if data.len() > MAX_BLOCK {
        return Err(bad("term block too large"));
    }
    if data.len() < 2 {
        return Err(bad("truncated term block"));
    }
    let count = u16::from_le_bytes(data[..2].try_into().unwrap()) as usize;
    if count == 0 || count > 256 {
        return Err(bad("invalid term block count"));
    }
    Ok(count)
}
/// Every entry of a complete bounded block in order, as its ID and UTF-8 text, rebuilt in one reused buffer; the
/// framing checks of `decode`, without parsing the terms. `lean` as for `encode`.
pub(super) fn walk(data: &[u8], lean: bool, f: &mut dyn FnMut(TermId, &str) -> io::Result<()>) -> io::Result<()> {
    let count = count(data)?;
    let mut pos = 2usize;
    let mut previous: Vec<u8> = Vec::new();
    let mut previous_id: Option<u64> = None;
    for _ in 0..count {
        let (id, prefix, suffix, header) = if lean {
            let mut p = pos;
            let delta = get_varint(data, &mut p)?;
            let id = match previous_id {
                None => delta,
                Some(prev) => prev.checked_add(delta).filter(|_| delta > 0).ok_or_else(|| bad("invalid term block prefix or ID"))?,
            };
            let prefix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            let suffix = usize::try_from(get_varint(data, &mut p)?).map_err(|_| bad("term too large"))?;
            (TermId(id), prefix, suffix, p)
        } else {
            let header = pos
                .checked_add(16)
                .filter(|v| *v <= data.len())
                .ok_or_else(|| bad("truncated term header"))?;
            let id = TermId(u64::from_le_bytes(data[pos..pos + 8].try_into().unwrap()));
            let prefix = u32::from_le_bytes(data[pos + 8..pos + 12].try_into().unwrap()) as usize;
            let suffix = u32::from_le_bytes(data[pos + 12..header].try_into().unwrap()) as usize;
            (id, prefix, suffix, header)
        };
        previous_id = Some(id.0);
        let end = header
            .checked_add(suffix)
            .filter(|v| *v <= data.len())
            .ok_or_else(|| bad("truncated term suffix"))?;
        prefix
            .checked_add(suffix)
            .filter(|v| *v <= MAX_TERM)
            .ok_or_else(|| bad("term too large"))?;
        if id.0 == 0 || prefix > previous.len() {
            return Err(bad("invalid term block prefix or ID"));
        }
        previous.truncate(prefix);
        previous.extend_from_slice(&data[header..end]);
        f(id, std::str::from_utf8(&previous).map_err(|_| bad("invalid term UTF-8"))?)?;
        pos = end;
    }
    if pos != data.len() {
        return Err(bad("trailing term block bytes"));
    }
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    use triplelight_rdf::{BlankNode, Literal, NamedNode};
    #[test]
    fn terms_roundtrip_and_malformed_blocks_fail() {
        let terms = vec![
            (TermId(1), NamedNode::new("urn:é").unwrap().into()),
            (TermId(2), BlankNode::new("node1").unwrap().into()),
            (
                TermId(3),
                Literal::new_language_tagged_literal("hello", "en")
                    .unwrap()
                    .into(),
            ),
            (
                TermId(u64::MAX),
                Literal::new_simple_literal("hello world").into(),
            ),
        ];
        let bytes = encode(&terms, false).unwrap();
        assert_eq!(decode(&bytes, false, true).unwrap(), terms);
        for n in 0..bytes.len() {
            assert!(decode(&bytes[..n], false, true).is_err());
        }
        let mut badbytes = bytes.clone();
        badbytes[10..14].copy_from_slice(&u32::MAX.to_le_bytes());
        assert!(decode(&badbytes, false, true).is_err());
        let mut extra = bytes;
        extra.push(0);
        assert!(decode(&extra, false, true).is_err());
    }
    #[test]
    fn lean_blocks_roundtrip_shrink_and_reject_malformed_input() {
        let iri = |i: u64| -> Term { NamedNode::new(format!("http://example.org/resource/item{i:06}")).unwrap().into() };
        // Consecutive IDs, as in most blocks, plus a gap and a large final ID.
        let mut terms: Vec<(TermId, Term)> = (0..200u64).map(|i| (TermId((1 << 60) | (i + 1)), iri(i))).collect();
        terms.push((TermId((1 << 60) | 10_000), iri(10_000)));
        terms.push((TermId(u64::MAX), Literal::new_simple_literal("é and a long tail".repeat(20)).into()));
        let lean = encode(&terms, true).unwrap();
        let old = encode(&terms, false).unwrap();
        assert_eq!(decode(&lean, true, true).unwrap(), terms);
        assert_eq!(decode(&old, false, true).unwrap(), terms);
        assert!(old.len() - lean.len() >= 12 * 200, "framing shrinks by about 13 bytes per entry: {} against {}", lean.len(), old.len());
        for n in 0..lean.len() { assert!(decode(&lean[..n], true, true).is_err(), "truncated at {n}") }
        let mut extra = lean.clone();
        extra.push(0);
        assert!(decode(&extra, true, true).is_err());
        // A zero ID delta (a repeated ID) and a noncanonical varint are refused.
        let mut dup = vec![2, 0];
        for (id, _) in [(5u64, ()), (0, ())] { put_varint(&mut dup, id); put_varint(&mut dup, 0); put_varint(&mut dup, 3); dup.extend_from_slice(b"<a>") }
        assert!(decode(&dup, true, true).is_err());
        let mut pos = 0;
        assert!(get_varint(&[0x81, 0x00], &mut pos).is_err());
        assert!(encode(&[(TermId(5), iri(1)), (TermId(5), iri(2))], true).is_err(), "IDs must ascend in a lean block");
    }
    #[test]
    fn noncanonical_text_is_refused_only_when_canonical_is_checked() {
        // `"a"^^xsd:string` parses, but serializes as `"a"`: text an older or a buggy writer could have stored.
        let text = br#""a"^^<http://www.w3.org/2001/XMLSchema#string>"#;
        let mut block = vec![1, 0];
        put_varint(&mut block, (3 << 60) | 1);
        put_varint(&mut block, 0);
        put_varint(&mut block, text.len() as u64);
        block.extend_from_slice(text);
        assert!(decode(&block, true, true).is_err(), "verify refuses noncanonical text");
        let rows = decode(&block, true, false).unwrap();
        assert_eq!(rows[0].1.to_string(), "\"a\"", "the read path takes the parsed term");
        // Text that does not parse is refused either way.
        let mut bad = vec![1, 0];
        put_varint(&mut bad, 1);
        put_varint(&mut bad, 0);
        put_varint(&mut bad, 3);
        bad.extend_from_slice(b"<a ");
        assert!(decode(&bad, true, false).is_err());
    }
}

/// `RDFDID04` (#105): a one-byte codec tag, then the lean block (`encode(_, true)`): stored as is (`RAW`), or as one
/// zstd frame (`ZSTD`). The dictionary writer compresses literal blocks, whose text front coding barely shrinks
/// (`docs/literal-compression-v1/`), and only when that is smaller; IRI blocks stay raw.
pub(super) const RAW: u8 = 0;
pub(super) const ZSTD: u8 = 1;
const ZSTD_LEVEL: i32 = 3;

pub(super) fn encode_tagged(entries: &[(TermId, Term)], compress: bool) -> io::Result<Vec<u8>> {
    encode_tagged_from(encode(entries, true)?, compress)
}
/// `encode_tagged` over canonical texts (see `encode_texts`).
pub(super) fn encode_tagged_texts<S: AsRef<[u8]>>(entries: &[(u64, S)], compress: bool) -> io::Result<Vec<u8>> {
    encode_tagged_from(encode_texts(entries, true)?, compress)
}
fn encode_tagged_from(lean: Vec<u8>, compress: bool) -> io::Result<Vec<u8>> {
    if compress {
        let packed = zstd::bulk::compress(&lean, ZSTD_LEVEL)?;
        if packed.len() < lean.len() {
            let mut out = Vec::with_capacity(packed.len() + 1);
            out.push(ZSTD);
            out.extend_from_slice(&packed);
            return Ok(out);
        }
    }
    let mut out = Vec::with_capacity(lean.len() + 1);
    out.push(RAW);
    out.extend_from_slice(&lean);
    Ok(out)
}

/// Decodes an `RDFDID04` block; `canonical` as for `decode`. A zstd frame may not expand past the largest lean block.
pub(super) fn decode_tagged(data: &[u8], canonical: bool) -> io::Result<Vec<(TermId, Term)>> {
    decode(&untag(data)?, true, canonical)
}
/// The lean block inside an `RDFDID04` block: borrowed when stored raw, decompressed when zstd. A zstd frame may not
/// expand past the largest lean block.
pub(super) fn untag(data: &[u8]) -> io::Result<std::borrow::Cow<'_, [u8]>> {
    match data.split_first() {
        Some((&RAW, rest)) => Ok(std::borrow::Cow::Borrowed(rest)),
        Some((&ZSTD, rest)) => {
            // The declared size is checked first, before the workspace or the output buffer exists.
            let size = unpacked_len(data)?.ok_or_else(|| bad("invalid compressed term block"))?;
            // A static context in its own fixed workspace for this decode only: its bytes are in the caller's hold
            // (`decompressor_bytes`, reserved beside `unpacked_len`) and freed with it, never kept past it.
            let ctx = StaticDctx::new()?;
            Ok(std::borrow::Cow::Owned(unpack_with(&ctx, size, rest)?))
        }
        _ => Err(bad("invalid term block codec")),
    }
}
/// The zstd frame `rest` decompressed through `ctx` into a buffer of exactly `size` bytes: the frame's declared size,
/// already checked by the caller (`unpacked_len`) and reserved. zstd fills it single-shot and the decode fails unless
/// it writes exactly `size` bytes.
fn unpack_with(ctx: &StaticDctx, size: usize, rest: &[u8]) -> io::Result<Vec<u8>> {
    let mut out: Vec<u8> = Vec::with_capacity(size);
    use zstd::zstd_safe::zstd_sys::{ZSTD_decompressDCtx, ZSTD_isError};
    // SAFETY: `ctx.ctx` is a live static context over `ctx`'s workspace; `out` has `size` bytes of capacity and
    // the source is a valid slice; the length is set only to what zstd reports it wrote, checked against `size`.
    let written = unsafe { ZSTD_decompressDCtx(ctx.ctx, out.as_mut_ptr().cast(), size, rest.as_ptr().cast(), rest.len()) };
    if unsafe { ZSTD_isError(written) } != 0 || written != size { return Err(bad("invalid compressed term block")) }
    unsafe { out.set_len(written) };
    Ok(out)
}
/// A zstd decompression context in a fixed workspace (`ZSTD_initStaticDCtx`) for one decode: single-shot decoding into
/// the caller's buffer needs no window buffer, and a static context cannot allocate past its workspace, so its memory
/// is exactly `decompressor_bytes`, a bound known before decoding.
struct StaticDctx { _workspace: Box<[u64]>, ctx: *mut zstd::zstd_safe::zstd_sys::ZSTD_DCtx }
impl StaticDctx {
    fn new() -> io::Result<Self> {
        let words = decompressor_bytes() / 8;
        let mut workspace = vec![0u64; words].into_boxed_slice();
        // SAFETY: the workspace is 8-byte aligned, `words * 8` bytes long, and outlives the context (both live in this
        // value, dropped together; zstd frees nothing of a static context).
        let ctx = unsafe { zstd::zstd_safe::zstd_sys::ZSTD_initStaticDCtx(workspace.as_mut_ptr().cast(), words * 8) };
        if ctx.is_null() { return Err(io::Error::other("zstd static decompression context")) }
        Ok(StaticDctx { _workspace: workspace, ctx })
    }
}
/// For an `RDFDID04` block: the bytes `untag` decompresses it into, from the zstd frame header in `data` (no read, no
/// decompression), so the caller can reserve them first; `None` for a raw block. A frame that does not declare its
/// size, or declares more than the largest lean block, is invalid.
pub(super) fn unpacked_len(data: &[u8]) -> io::Result<Option<usize>> {
    match data.split_first() {
        Some((&RAW, _)) => Ok(None),
        Some((&ZSTD, rest)) => match zstd::zstd_safe::get_frame_content_size(rest) {
            Ok(Some(n)) if n as usize <= MAX_BLOCK => Ok(Some(n as usize)),
            _ => Err(bad("invalid compressed term block")),
        },
        _ => Err(bad("invalid term block codec")),
    }
}
/// The bytes one static decompression context occupies (`ZSTD_estimateDCtxSize`, rounded to whole words):
/// fixed for this zstd build, independent of what it decodes (single-shot decoding keeps no window). Checked once per
/// process (`check_decompressor`) by decoding a mixed 4 KiB frame through a static context of exactly this size.
pub(super) fn decompressor_bytes() -> usize {
    static BYTES: std::sync::OnceLock<usize> = std::sync::OnceLock::new();
    *BYTES.get_or_init(|| {
        // SAFETY: a pure size query.
        unsafe { zstd::zstd_safe::zstd_sys::ZSTD_estimateDCtxSize() }.div_ceil(8) * 8
    })
}
/// The probe `decompressor_bytes` documents: a static context of that size decodes a mixed frame (the context's
/// size does not depend on the frame's, so 4 KiB stands for every block). A base refuses to open if it fails. Run
/// within `probe_hold()` bytes of the opening thread's dictionary slot (sample, frame and output beside one context).
pub(super) const PROBE_BYTES: usize = 4 << 10;
pub(super) fn probe_hold() -> usize { 3 * PROBE_BYTES + decompressor_bytes() }
pub(super) fn check_decompressor() -> io::Result<()> {
    static CHECKED: std::sync::OnceLock<Result<(), String>> = std::sync::OnceLock::new();
    CHECKED.get_or_init(|| {
        // A frame built here, not by the compressor (whose context would sit outside the probe's hold): a single-
        // segment zstd frame declaring PROBE_BYTES, an RLE block of half that and a raw block of the rest.
        let half = PROBE_BYTES / 2;
        let mut sample = vec![b'x'; half];
        sample.extend((0..PROBE_BYTES - half).map(|i| (i as u32).wrapping_mul(2654435761).to_le_bytes()[3]));
        let mut block = vec![ZSTD];
        block.extend_from_slice(&0xFD2F_B528u32.to_le_bytes());
        block.push(0b0110_0000); // Frame_Content_Size in 2 bytes (value - 256), Single_Segment, no checksum or dictionary
        block.extend_from_slice(&((PROBE_BYTES - 256) as u16).to_le_bytes());
        let header = |size: usize, kind: u32, last: bool| ((size as u32) << 3 | kind << 1 | u32::from(last)).to_le_bytes();
        block.extend_from_slice(&header(half, 1, false)[..3]); // RLE
        block.push(b'x');
        block.extend_from_slice(&header(PROBE_BYTES - half, 0, true)[..3]); // raw, last
        block.extend_from_slice(&sample[half..]);
        let out = untag(&block).map_err(|e| e.to_string())?;
        if out.as_ref() != sample.as_slice() { return Err("zstd static context probe decoded different bytes".into()) }
        Ok(())
    }).clone().map_err(io::Error::other)
}

#[cfg(test)]
mod tagged_tests {
    use super::*;
    use triplelight_rdf::{Literal, NamedNode};
    #[test]
    fn literal_blocks_compress_round_trip_and_reject_bad_frames() {
        let words = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta"];
        let lits: Vec<(TermId, Term)> = (0..200u64)
            .map(|i| (TermId((3 << 60) | (i + 1)), Literal::new_language_tagged_literal(
                (0..40).map(|k| words[((i * 7 + k * 3) % 6) as usize]).collect::<Vec<_>>().join(" "), "en").unwrap().into()))
            .collect();
        let packed = encode_tagged(&lits, true).unwrap();
        let raw = encode_tagged(&lits, false).unwrap();
        assert_eq!(packed[0], ZSTD);
        assert_eq!(raw[0], RAW);
        assert!(packed.len() * 2 < raw.len(), "generated text compresses: {} against {}", packed.len(), raw.len());
        assert_eq!(decode_tagged(&packed, true).unwrap(), lits);
        assert_eq!(decode_tagged(&raw, true).unwrap(), lits);
        // An incompressible block is kept raw even when compression is asked for.
        let iri: Vec<(TermId, Term)> = vec![(TermId((1 << 60) | 1), NamedNode::new("urn:x").unwrap().into())];
        assert_eq!(encode_tagged(&iri, true).unwrap()[0], RAW);
        for bad in [vec![], vec![7, 1, 2], vec![ZSTD, 1, 2, 3], packed[..packed.len() - 1].to_vec()] {
            assert!(decode_tagged(&bad, true).is_err());
        }
    }
    /// A zstd frame header for the tests below: magic, then `descriptor` and its fields.
    fn frame(descriptor: &[u8], blocks: &[u8]) -> Vec<u8> {
        let mut f = vec![ZSTD];
        f.extend_from_slice(&0xFD2F_B528u32.to_le_bytes());
        f.extend_from_slice(descriptor);
        f.extend_from_slice(blocks);
        f
    }
    /// A raw, last zstd block of `bytes`.
    fn raw_last(bytes: &[u8]) -> Vec<u8> {
        let mut b = ((bytes.len() as u32) << 3 | 1).to_le_bytes()[..3].to_vec();
        b.extend_from_slice(bytes);
        b
    }
    /// The pre-decode bound (#243 hard cap): the output size comes from the frame header before anything is allocated,
    /// and only a frame that declares it, within the largest lean block, is decoded; one that writes more than it
    /// declared fails without writing past its buffer.
    #[test]
    fn a_zstd_frame_is_bounded_before_it_is_decoded() {
        let body = vec![b'q'; 300];
        // Declares its size (2-byte Frame_Content_Size, single segment): bounded and decoded.
        let ok = frame(&[0b0110_0000, 300u16.wrapping_sub(256).to_le_bytes()[0], 300u16.wrapping_sub(256).to_le_bytes()[1]], &raw_last(&body));
        assert_eq!(unpacked_len(&ok).unwrap(), Some(300));
        assert_eq!(untag(&ok).unwrap().as_ref(), body.as_slice());
        // No Frame_Content_Size (window descriptor only): no bound, so refused before decoding.
        let undeclared = frame(&[0b0000_0000, 0], &raw_last(&body));
        assert!(unpacked_len(&undeclared).is_err());
        assert!(untag(&undeclared).is_err());
        // Declares more than the largest lean block (4-byte size): refused from the header alone.
        let mut huge = vec![0b1010_0000];
        huge.extend_from_slice(&((MAX_BLOCK + 1) as u32).to_le_bytes());
        let huge = frame(&huge, &raw_last(&body));
        assert!(unpacked_len(&huge).is_err());
        assert!(untag(&huge).is_err());
        // Declares 200 (1-byte Frame_Content_Size, single segment) but carries 300: zstd stops at the declared
        // capacity and the decode fails.
        let lying = frame(&[0b0010_0000, 200], &raw_last(&body));
        assert_eq!(unpacked_len(&lying).unwrap(), Some(200));
        assert!(untag(&lying).is_err());
    }
    /// The fixed workspace (#243): a static context of exactly `decompressor_bytes` decodes the largest block the
    /// format allows, from a frame compressed with windowLog configured at 27 (the most the encoder may use) and
    /// long-distance matching, and that same context reports a size within its workspace after the decode.
    #[test]
    fn the_static_context_decodes_the_largest_block_within_its_workspace() {
        let mut data = Vec::with_capacity(MAX_BLOCK);
        let mut x = 0x9e37_79b9u32;
        while data.len() < MAX_BLOCK {
            x ^= x << 13; x ^= x >> 17; x ^= x << 5;
            // Mixed: repeated phrases (long matches far apart) and noise.
            if x.is_multiple_of(3) { data.extend_from_slice(b"<http://example.org/a/long/repeated/prefix/") } else { data.push(x as u8) }
        }
        data.truncate(MAX_BLOCK);
        let mut c = zstd::bulk::Compressor::new(3).unwrap();
        c.set_parameter(zstd::stream::raw::CParameter::WindowLog(27)).unwrap();
        c.set_parameter(zstd::stream::raw::CParameter::EnableLongDistanceMatching(true)).unwrap();
        let mut block = vec![ZSTD];
        block.extend(c.compress(&data).unwrap());
        let size = unpacked_len(&block).unwrap().unwrap();
        assert_eq!(size, MAX_BLOCK);
        let ctx = StaticDctx::new().unwrap();
        assert_eq!(unpack_with(&ctx, size, &block[1..]).unwrap(), data, "decoded through this context");
        // SAFETY: a size query on the live static context that just decoded the frame.
        let size = unsafe { zstd::zstd_safe::zstd_sys::ZSTD_sizeof_DCtx(ctx.ctx) };
        assert!(size <= decompressor_bytes(), "static context {size} within its workspace {}", decompressor_bytes());
    }
}
