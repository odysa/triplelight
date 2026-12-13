use std::sync::{OnceLock, mpsc};
use std::thread;

use super::pending_read::IoJob;

const QUEUED_READS: usize = 4;
static QUEUE: OnceLock<Option<mpsc::SyncSender<IoJob>>> = OnceLock::new();

/// Lazily share one reader across scans in the development configuration.
/// A full or unavailable queue leaves the next read to demand.
pub(super) fn try_enqueue(job: IoJob) -> bool {
    QUEUE
        .get_or_init(start_queue)
        .as_ref()
        .is_some_and(|queue| queue.try_send(job).is_ok())
}

fn start_queue() -> Option<mpsc::SyncSender<IoJob>> {
    let (queue, jobs) = mpsc::sync_channel::<IoJob>(QUEUED_READS);
    thread::Builder::new()
        .name("triplelight-read-ahead".into())
        .spawn(move || {
            for job in jobs {
                job();
            }
        })
        .ok()?;
    Some(queue)
}

#[cfg(test)]
mod tests {
    use std::sync::mpsc;
    use std::time::Duration;

    use super::{QUEUED_READS, start_queue};

    #[test]
    fn a_full_queue_rejects_speculative_work() {
        let queue = start_queue().unwrap();
        let (started_tx, started) = mpsc::channel();
        let (resume, resume_rx) = mpsc::channel();
        let timeout = Duration::from_secs(5);
        assert!(queue.try_send(Box::new(move || {
            started_tx.send(()).unwrap();
            let _ = resume_rx.recv_timeout(timeout);
        })).is_ok());
        started.recv_timeout(timeout).unwrap();

        let (finished, observed) = mpsc::channel();
        for _ in 0..QUEUED_READS {
            let finished = finished.clone();
            assert!(queue.try_send(Box::new(move || finished.send(()).unwrap())).is_ok());
        }
        let overflow = queue.try_send(Box::new(|| panic!("queue admitted one extra job")));
        assert!(matches!(overflow, Err(mpsc::TrySendError::Full(_))));
        resume.send(()).unwrap();
        for _ in 0..QUEUED_READS {
            observed.recv_timeout(timeout).unwrap();
        }
    }
}
