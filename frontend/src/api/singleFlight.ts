/**
 * Run a polling task at most once at a time. A call made while the previous
 * run is still in flight is skipped, not queued: a slow backend must not build
 * an unbounded request backlog. The next interval schedules the next run.
 */
export function singleFlight<T>(
  task: () => Promise<T>,
): () => Promise<T | undefined> {
  let inFlight: Promise<T> | null = null;
  return () => {
    if (inFlight !== null) {
      return Promise.resolve(undefined);
    }
    const current = task().finally(() => {
      if (inFlight === current) {
        inFlight = null;
      }
    });
    inFlight = current;
    return current;
  };
}
