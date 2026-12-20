//! Loopback load driver for fairness.py. One thread and one reusable
//! response buffer per client, with no allocation of an answer per request.
use std::io::{BufRead, BufReader, Write};
use std::net::TcpStream;
use std::sync::Barrier;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};
use std::{env, fs, thread};

struct Query {
    name: &'static str,
    request: String,
    answer: Vec<u8>,
}

impl Query {
    fn load(name: &'static str) -> Self {
        let body = fs::read_to_string(format!("{name}.form")).unwrap();
        let request = format!(
            "POST /sparql HTTP/1.1\r\nHost: localhost\r\nAccept: application/sparql-results+json\r\n\
             Content-Type: application/x-www-form-urlencoded\r\nConnection: close\r\n\
             Content-Length: {}\r\n\r\n{body}",
            body.len()
        );
        let answer = fs::read(format!("{name}.json")).unwrap();
        Self {
            name,
            request,
            answer,
        }
    }
}

// TripleLight sends either Content-Length or HTTP/1.1 chunks without trailers.
fn read_body(mut reader: impl BufRead, mut buf: &mut [u8]) {
    let mut header = String::new();
    let mut chunked = false;
    let mut length = None;
    loop {
        header.clear();
        assert!(reader.read_line(&mut header).unwrap() > 0);
        if header == "\r\n" {
            break;
        }
        let (name, value) = header.split_once(':').unwrap();
        if name.eq_ignore_ascii_case("content-length") {
            length = Some(value.trim().parse::<usize>().unwrap());
        } else if name.eq_ignore_ascii_case("transfer-encoding") {
            assert!(value.trim().eq_ignore_ascii_case("chunked"));
            chunked = true;
        }
    }
    if !chunked {
        assert_eq!(length, Some(buf.len()));
        return reader.read_exact(buf).unwrap();
    }
    assert!(length.is_none());
    loop {
        header.clear();
        assert!(reader.read_line(&mut header).unwrap() > 0);
        let size = usize::from_str_radix(header.trim(), 16).unwrap();
        let (chunk, rest) = buf.split_at_mut(size);
        reader.read_exact(chunk).unwrap();
        let mut crlf = [0u8; 2];
        reader.read_exact(&mut crlf).unwrap();
        assert_eq!(&crlf, b"\r\n");
        buf = rest;
        if size == 0 {
            break;
        }
    }
    assert!(buf.is_empty(), "incomplete chunked body");
}

struct Sample {
    name: &'static str,
    start: u128,
    status: u128,
    end: u128,
}

fn post(port: u16, query: &Query, scratch: &mut [u8], origin: Instant) -> Sample {
    let buf = &mut scratch[..query.answer.len()];
    let start = origin.elapsed().as_nanos();
    let mut socket = TcpStream::connect(("127.0.0.1", port)).unwrap();
    socket
        .set_read_timeout(Some(Duration::from_secs(180)))
        .unwrap();
    socket.write_all(query.request.as_bytes()).unwrap();
    let mut reader = BufReader::new(socket);
    let mut line = String::new();
    reader.read_line(&mut line).unwrap();
    let status = origin.elapsed().as_nanos();
    assert_eq!(line.split_whitespace().nth(1), Some("200"), "{line}");
    read_body(&mut reader, buf);
    let end = origin.elapsed().as_nanos();
    assert!(buf == query.answer, "answer changed for {}", query.name);
    Sample {
        name: query.name,
        start,
        status,
        end,
    }
}

fn main() {
    // Fail the entire run immediately on any client error, including before
    // the warm-up barrier, where other threads could otherwise wait forever.
    std::panic::set_hook(Box::new(|info| {
        eprintln!("{info}");
        std::process::exit(1);
    }));
    let args: Vec<_> = env::args().collect();
    let port = args[1].parse().unwrap();
    let clients: usize = args[2].parse().unwrap();
    let case = &args[3];
    let rounds: usize = args[4].parse().unwrap();
    let queries = &["q14", "point", "join"].map(Query::load);
    let ready = &Barrier::new(clients);
    let active = &AtomicUsize::new(clients - 1);
    let origin = Instant::now();
    let mut results = Vec::new();
    thread::scope(|scope| {
        let mut handles = Vec::new();
        for id in 0..clients {
            handles.push(scope.spawn(move || {
                let observer = case == "burst" && id == 0;
                let cycle = match case.as_str() {
                    "burst" if observer => vec![1, 2],
                    "large" | "burst" => vec![0],
                    "small" => vec![1, 2],
                    "mixed" => [vec![0], [1, 2].repeat(8)].concat(),
                    _ => unreachable!(),
                };
                let size = cycle
                    .iter()
                    .map(|&i| queries[i].answer.len())
                    .max()
                    .unwrap();
                let mut buf = vec![0; size];
                let mut samples = Vec::new();
                ready.wait();
                for &i in &cycle {
                    samples.push(post(port, &queries[i], &mut buf, origin));
                }
                ready.wait();
                let mut run_cycle = || {
                    for j in 0..cycle.len() {
                        let i = cycle[(id + j) % cycle.len()];
                        samples.push(post(port, &queries[i], &mut buf, origin));
                    }
                };
                if observer {
                    while active.load(Ordering::Acquire) > 0 {
                        run_cycle();
                    }
                } else {
                    // In burst mode client zero only probes. Distribute all
                    // requested rounds, including any remainder, among the rest.
                    let first = usize::from(case == "burst");
                    for _ in ((id - first)..rounds).step_by(clients - first) {
                        run_cycle();
                    }
                    if case == "burst" {
                        active.fetch_sub(1, Ordering::Release);
                    }
                }
                (cycle.len(), samples)
            }));
        }
        for handle in handles {
            results.push(handle.join().unwrap())
        }
    });
    for (id, (warm, samples)) in results.into_iter().enumerate() {
        for (i, s) in samples.into_iter().enumerate() {
            let phase = if i < warm { "warmup" } else { "timed" };
            println!("{phase} {id} {} {} {} {}", s.name, s.start, s.status, s.end);
        }
    }
}
