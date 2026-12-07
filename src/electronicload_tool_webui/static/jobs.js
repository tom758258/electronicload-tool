import { request, snapshotStream } from "./api.js";
export function active(job) { return job.status === "queued" || job.status === "running"; }
const terminal = job => ["completed", "failed", "cancelled"].includes(job.status);

// Subscribe to snapshots, not an event log. A reconnect needs only the current
// job, and a lost stream must never cause another POST of the command.
export async function followJobStream(jobId, onUpdate) {
  const path = "/api/jobs/" + encodeURIComponent(jobId);
  let marker, finalJob, progress = [], progressEnd = 0;
  function accept(job) {
    if (!job || job.job_id !== jobId || (!active(job) && !terminal(job))) {
      throw new Error("Invalid job snapshot.");
    }
    if (finalJob) return;
    if (Array.isArray(job.progress_samples)) {
      const offset = job.progress_offset ?? 0;
      const end = offset + job.progress_samples.length;
      if (offset <= progressEnd - progress.length || offset > progressEnd) {
        // A fresh snapshot or a gap after old rows rolled out of retention.
        progress = job.progress_samples;
      } else {
        progress = progress.concat(job.progress_samples.slice(progressEnd - offset));
      }
      if (job.progress_limit !== undefined && progress.length > job.progress_limit) {
        progress = progress.slice(-job.progress_limit);
      }
      progressEnd = end;
      job = { ...job, progress_offset: progressEnd - progress.length, progress_samples: progress };
    }
    const next = job.status + ":" + Boolean(job.cancel_requested) + ":" + (job.progress_samples ? progressEnd : 0);
    if (next !== marker) {
      onUpdate(job);
      marker = next;
    }
    if (terminal(job)) finalJob = job;
  }
  for (;;) {
    const controller = new AbortController();
    try {
      await snapshotStream(path + "/events", controller.signal, job => {
        accept(job);
        if (finalJob) controller.abort();
      });
    } catch (_) {
      // HTTP snapshot below reconciles a closed or unavailable SSE response.
    } finally { controller.abort(); }
    if (finalJob) return finalJob;
    let snapshot;
    try {
      snapshot = await request(path);
    } catch (err) {
      // A temporary network/server failure can affect both the stream and GET.
      // Permanent client errors need explicit recovery instead of endless retry.
      if (err.status && err.status < 500 && ![408, 429].includes(err.status)) throw err;
    }
    if (snapshot !== undefined) accept(snapshot);
    if (finalJob) return finalJob;
    // Bound fallback and retry cadence; a healthy stream performs no status GETs.
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
}
