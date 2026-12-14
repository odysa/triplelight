//! Client-controlled sizes on the HTTP layer are capped: the request line, header lines and their count, query and
//! update bodies, the discard of a body the server does not read, and identity responses of unknown length. The
//! vendored tiny-http is outside the workspace, so its own unit tests do not run in CI; these drive it through the
//! server instead. Runs only when the `server` feature is built.
//!
//! Each oversized input below is sent so that the server reads all of it before answering (it stops reading exactly
//! where the input ends): closing a socket with unread data can make the kernel reset it before the client reads the
//! answer, which is a client-side effect, not what these tests check.
use std::io::{Read, Write};
use std::net::{Shutdown, TcpStream};
use std::process::Child;
use std::time::Duration;

use super::server_spawn::spawn_server;

/// `vendor/tiny_http/src/client.rs`: the longest request line, the longest header line, the most header lines.
const MAX_REQUEST_LINE: usize = 1024 * 1024;
const MAX_HEADER_LINE: usize = 64 * 1024;
const MAX_HEADERS: usize = 128;
/// `src/bin/server.rs`: the largest update body.
const MAX_UPDATE_BYTES: u64 = 64 << 20;

struct Server(Child, u16, std::path::PathBuf);
impl Drop for Server {
    fn drop(&mut self) { let _ = self.0.kill(); let _ = self.0.wait(); let _ = std::fs::remove_dir_all(&self.2); }
}

fn start(name: &str) -> Server {
    let dir = std::env::temp_dir().join(format!("tl-limits-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&dir);
    let (port, child) = spawn_server(&dir, &["--allow-unauthenticated-updates"], &[], Duration::from_secs(10));
    Server(child, port, dir)
}

/// Sends `raw`, optionally closes the sending half, and returns everything the server answers.
fn exchange(port: u16, raw: &[u8], close_send: bool) -> String {
    let mut s = TcpStream::connect(("127.0.0.1", port)).unwrap();
    s.set_read_timeout(Some(Duration::from_secs(30))).unwrap();
    s.write_all(raw).unwrap();
    if close_send { s.shutdown(Shutdown::Write).unwrap(); }
    let mut r = Vec::new();
    s.read_to_end(&mut r).unwrap();
    String::from_utf8_lossy(&r).into_owned()
}

fn ask(port: u16) -> String {
    let q = "ASK { }";
    let raw = format!("POST /sparql HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nContent-Length: {}\r\n\r\n{q}", q.len());
    exchange(port, raw.as_bytes(), false)
}

#[test]
fn a_request_line_past_its_limit_gets_414() {
    let s = start("line");
    // The server reads `MAX_REQUEST_LINE + 2` bytes of a line before refusing it; the line is exactly that long.
    let mut raw = b"GET /".to_vec();
    raw.resize(MAX_REQUEST_LINE + 2, b'a');
    let answer = exchange(s.1, &raw, false);
    assert!(answer.starts_with("HTTP/1.1 414"), "{answer:.80}");
    assert!(ask(s.1).contains("true"), "the server still answers");
}

#[test]
fn a_header_line_past_its_limit_gets_431() {
    let s = start("header");
    let mut raw = b"GET /sparql?query=ASK%7B%7D HTTP/1.1\r\nX-Filler: ".to_vec();
    let line_start = raw.len() - "X-Filler: ".len();
    raw.resize(line_start + MAX_HEADER_LINE + 2, b'a');
    let answer = exchange(s.1, &raw, false);
    assert!(answer.starts_with("HTTP/1.1 431"), "{answer:.80}");
    assert!(ask(s.1).contains("true"), "the server still answers");
}

#[test]
fn more_header_lines_than_the_limit_get_431() {
    let s = start("count");
    // The server refuses on reading header line `MAX_HEADERS + 1`, before the blank line that would end the head.
    let mut raw = "GET /sparql?query=ASK%7B%7D HTTP/1.1\r\n".to_string();
    for i in 0..=MAX_HEADERS { raw.push_str(&format!("X-H{i}: v\r\n")); }
    let answer = exchange(s.1, raw.as_bytes(), false);
    assert!(answer.starts_with("HTTP/1.1 431"), "{answer:.80}");
    // The same number of headers minus one is a normal request.
    let mut raw = "GET /sparql?query=ASK%7B%7D HTTP/1.0\r\n".to_string();
    for i in 0..MAX_HEADERS { raw.push_str(&format!("X-H{i}: v\r\n")); }
    raw.push_str("\r\n");
    let answer = exchange(s.1, raw.as_bytes(), false);
    assert!(answer.starts_with("HTTP/1.0 200") || answer.starts_with("HTTP/1.1 200"), "{answer:.80}");
}

#[test]
fn an_update_declared_past_its_limit_gets_413_before_its_body_is_read() {
    let s = start("update");
    let raw = format!("POST /update HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/sparql-update\r\nContent-Length: {}\r\n\r\n", MAX_UPDATE_BYTES + 1);
    let answer = exchange(s.1, raw.as_bytes(), true);
    assert!(answer.starts_with("HTTP/1.0 413") || answer.starts_with("HTTP/1.1 413"), "{answer:.80}");
    assert!(answer.contains("update too large"), "{answer}");
}

#[test]
fn a_huge_declared_length_left_unread_does_not_size_an_allocation() {
    let s = start("discard");
    // 1 TiB declared, nothing sent: the 413 path leaves the body unread, and discarding it once allocated the declared
    // length (the process aborted). The client closes its sending half so the discard ends at EOF.
    let raw = format!("POST /sparql HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nContent-Length: {}\r\n\r\n", 1u64 << 40);
    let answer = exchange(s.1, raw.as_bytes(), true);
    assert!(answer.starts_with("HTTP/1.0 413") || answer.starts_with("HTTP/1.1 413"), "{answer:.80}");
    assert!(ask(s.1).contains("true"), "the server is still up");
}

/// Reads until EOF or until `limit` passes; a reset after the answer arrived keeps what was read.
fn read_until_close(s: &mut TcpStream, limit: Duration) -> (String, bool) {
    s.set_read_timeout(Some(limit)).unwrap();
    let mut r = Vec::new();
    let closed = match s.read_to_end(&mut r) {
        Ok(_) => true,
        Err(e) => matches!(e.kind(), std::io::ErrorKind::ConnectionReset | std::io::ErrorKind::ConnectionAborted),
    };
    (String::from_utf8_lossy(&r).into_owned(), closed)
}

#[test]
fn a_refused_body_ends_the_connection_without_waiting_for_the_client() {
    let s = start("close");
    // The client declares 1 TiB, sends none of it and keeps its sending half open. The server must answer and close
    // well inside its 10 s read idle timeout, not wait for the body.
    let mut c = TcpStream::connect(("127.0.0.1", s.1)).unwrap();
    write!(c, "POST /sparql HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nContent-Length: {}\r\n\r\n", 1u64 << 40).unwrap();
    let t = std::time::Instant::now();
    let (answer, closed) = read_until_close(&mut c, Duration::from_secs(5));
    assert!(answer.starts_with("HTTP/1.1 413"), "{answer:.80}");
    assert!(closed && t.elapsed() < Duration::from_secs(3), "closed={closed} after {:?}", t.elapsed());
    // A chunked body past the query cap, refused after the server read 16 MiB + 1 of it, ends the connection too.
    let mut c = TcpStream::connect(("127.0.0.1", s.1)).unwrap();
    write!(c, "POST /sparql HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nTransfer-Encoding: chunked\r\n\r\n").unwrap();
    let chunk = vec![b' '; 1 << 20];
    // The server stops reading partway, so a late write can fail once it has closed: that is expected.
    for _ in 0..17 {
        let sent = write!(c, "{:x}\r\n", chunk.len()).and_then(|_| c.write_all(&chunk)).and_then(|_| c.write_all(b"\r\n"));
        if sent.is_err() { break }
    }
    let t = std::time::Instant::now();
    let (answer, closed) = read_until_close(&mut c, Duration::from_secs(5));
    assert!(answer.starts_with("HTTP/1.1 413"), "{answer:.80}");
    assert!(closed && t.elapsed() < Duration::from_secs(3), "closed={closed} after {:?}", t.elapsed());
    assert!(ask(s.1).contains("true"), "the server is still up");
}

#[test]
fn a_small_unread_body_keeps_the_connection_usable() {
    let s = start("reuse");
    // An update with an `Origin` header is refused before its 4 KiB body is read; the server discards those bytes
    // (within the discard limit) and answers the next request on the same connection.
    let body = "x".repeat(4096);
    let mut c = TcpStream::connect(("127.0.0.1", s.1)).unwrap();
    c.set_read_timeout(Some(Duration::from_secs(10))).unwrap();
    write!(c, "POST /update HTTP/1.1\r\nHost: localhost\r\nOrigin: http://example.org\r\nContent-Type: application/sparql-update\r\nContent-Length: {}\r\n\r\n{body}", body.len()).unwrap();
    let q = "ASK { }";
    write!(c, "POST /sparql HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/sparql-query\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{q}", q.len()).unwrap();
    let mut r = String::new();
    c.read_to_string(&mut r).unwrap();
    assert!(r.starts_with("HTTP/1.1 403"), "{r:.80}");
    assert_eq!(r.matches("HTTP/1.1 ").count(), 2, "two answers on one connection: {r}");
    assert!(r.contains("true"), "{r}");
}

#[test]
fn an_http_1_1_request_for_identity_coding_gets_a_chunked_answer() {
    let s = start("identity");
    // An identity body of unknown length would have to be buffered whole; an HTTP/1.1 client gets chunked instead.
    let u = "INSERT DATA { <urn:s1> <urn:p> \"v1\" . <urn:s2> <urn:p> \"v2\" }";
    let raw = format!("POST /update HTTP/1.0\r\nHost: localhost\r\nContent-Type: application/sparql-update\r\nContent-Length: {}\r\n\r\n{u}", u.len());
    let answer = exchange(s.1, raw.as_bytes(), false);
    assert!(answer.starts_with("HTTP/1.0 200") || answer.starts_with("HTTP/1.1 200"), "{answer:.80}");
    // A stored-ID answer is streamed, so its length is unknown when the head is written.
    let q = "SELECT ?s WHERE { ?s <urn:p> ?o }";
    let raw = format!("POST /sparql HTTP/1.1\r\nHost: localhost\r\nTE: identity\r\nContent-Type: application/sparql-query\r\nAccept: application/sparql-results+json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{q}", q.len());
    let answer = exchange(s.1, raw.as_bytes(), false);
    let head = answer.split("\r\n\r\n").next().unwrap().to_ascii_lowercase();
    assert!(head.starts_with("http/1.1 200"), "{head}");
    assert!(head.contains("transfer-encoding: chunked"), "{head}");
    assert!(!head.contains("content-length"), "{head}");
    assert!(answer.contains("urn:s1") && answer.contains("urn:s2"), "{answer}");
}
