use std::sync::{Arc, Mutex, mpsc};

pub(super) type IoJob = Box<dyn FnOnce() + Send>;
type Read<T> = Box<dyn FnOnce() -> Option<T> + Send>;

/// One outstanding window. The read closure owns the reservation until it
/// transfers the ready bytes and reservation to its result.
pub(super) struct PendingRead<T> {
    read: Arc<Mutex<Option<Read<T>>>>,
    result: mpsc::Receiver<Option<T>>,
}

impl<T: Send + 'static> PendingRead<T> {
    /// The pool accepts a job without waiting, or drops it and returns false.
    pub(super) fn submit(
        try_enqueue: impl FnOnce(IoJob) -> bool,
        read: impl FnOnce() -> Option<T> + Send + 'static,
    ) -> Option<Self> {
        let read: Arc<Mutex<Option<Read<T>>>> = Arc::new(Mutex::new(Some(Box::new(read))));
        let queued = Arc::clone(&read);
        let (sender, result) = mpsc::sync_channel(1);
        let accepted = try_enqueue(Box::new(move || {
            let read = queued.lock().unwrap().take();
            if let Some(read) = read {
                let _ = sender.send(read());
            }
        }));
        accepted.then_some(Self { read, result })
    }

    /// Demand takes a job that has not started, or joins the worker that
    /// already took it. Neither branch holds the job lock while doing I/O.
    pub(super) fn finish(self) -> Option<T> {
        let read = self.read.lock().unwrap().take();
        match read {
            Some(read) => read(),
            None => self.result.recv().ok().flatten(),
        }
    }
}

impl<T> Drop for PendingRead<T> {
    fn drop(&mut self) {
        // Drop a queued reservation outside the lock. In-flight work keeps
        // owning its reservation and drops its result if the scan has ended.
        let read = self.read.lock().unwrap().take();
        drop(read);
    }
}

#[cfg(test)]
mod tests {
    use std::sync::{Arc, mpsc};
    use std::sync::atomic::{AtomicUsize, Ordering};

    use super::{IoJob, PendingRead};

    #[test]
    fn demand_takes_queued_work_exactly_once() {
        let reads = Arc::new(AtomicUsize::new(0));
        let calls = reads.clone();
        let mut queued = None::<IoJob>;
        let pending = PendingRead::submit(
            |job| {
                queued = Some(job);
                true
            },
            move || {
                calls.fetch_add(1, Ordering::Relaxed);
                Some(7)
            },
        )
        .unwrap();

        assert_eq!(pending.finish(), Some(7));
        queued.take().unwrap()();
        assert_eq!(reads.load(Ordering::Relaxed), 1);
    }

    #[test]
    fn completed_work_is_collected_once() {
        let pending = PendingRead::submit(
            |job| {
                job();
                true
            },
            || Some(7),
        )
        .unwrap();
        assert_eq!(pending.finish(), Some(7));
    }

    #[test]
    fn saturation_and_cancellation_release_queued_resources() {
        let token = Arc::new(());
        let held = token.clone();
        let rejected: Option<PendingRead<()>> = PendingRead::submit(
            |_| false,
            move || {
                drop(held);
                unreachable!("a rejected job must never start");
            },
        );
        assert!(rejected.is_none());
        assert_eq!(Arc::strong_count(&token), 1);

        let held = token.clone();
        let mut queued = None::<IoJob>;
        let pending: PendingRead<()> = PendingRead::submit(
            |job| {
                queued = Some(job);
                true
            },
            move || {
                drop(held);
                unreachable!("a cancelled job must never start");
            },
        )
        .unwrap();
        assert_eq!(Arc::strong_count(&token), 2);
        drop(pending);
        assert_eq!(Arc::strong_count(&token), 1);
        queued.take().unwrap()();
    }

    #[test]
    fn cancelled_in_flight_read_holds_its_resource_until_completion() {
        let token = Arc::new(());
        let held = token.clone();
        let (started_tx, started) = mpsc::channel();
        let (resume, resume_rx) = mpsc::channel();
        let mut worker = None;
        let pending = PendingRead::submit(
            |job| {
                worker = Some(std::thread::spawn(job));
                true
            },
            move || {
                started_tx.send(()).unwrap();
                resume_rx.recv().unwrap();
                Some(held)
            },
        )
        .unwrap();

        started.recv().unwrap();
        drop(pending);
        assert_eq!(Arc::strong_count(&token), 2);
        resume.send(()).unwrap();
        worker.unwrap().join().unwrap();
        assert_eq!(Arc::strong_count(&token), 1);
    }
}
