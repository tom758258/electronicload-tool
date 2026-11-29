import { request } from "./api.js";
export function active(job) { return job.status === "queued" || job.status === "running"; }
export async function pollJob(jobId, onUpdate) {
  for (;;) {
    const job = await request(`/api/jobs/${encodeURIComponent(jobId)}`);
    onUpdate(job);
    if (!active(job)) return job;
    await new Promise(resolve => setTimeout(resolve, 250));
  }
}
