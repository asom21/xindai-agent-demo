import type { RunEvent, RunRecordResponse } from "../types";

export const orderedUniqueEvents = (events: RunEvent[]): RunEvent[] => {
  const ordered = events
    .map((event, originalIndex) => ({
      event,
      originalIndex,
      timestamp: Date.parse(event.timestamp),
    }))
    .sort(
      (left, right) =>
        left.timestamp - right.timestamp ||
        left.originalIndex - right.originalIndex,
    );
  const latestById = new Map<string, RunEvent>();
  for (const { event } of ordered) {
    latestById.delete(event.event_id);
    latestById.set(event.event_id, event);
  }
  return [...latestById.values()];
};

const isTerminalEvent = (event: RunEvent): boolean =>
  event.event_type === "run.completed" || event.event_type === "run.failed";

const terminalMatchesRecordStatus = (
  event: RunEvent,
  status: RunRecordResponse["status"],
): boolean => {
  if (status === "completed") {
    return event.event_type === "run.completed" && event.status === "completed";
  }
  if (status === "failed") {
    return event.event_type === "run.failed" && event.status === "failed";
  }
  if (status === "cancelled") {
    return event.event_type === "run.failed" && event.status === "cancelled";
  }
  return false;
};

export const selectAuthoritativeTerminal = (
  events: RunEvent[],
  status: RunRecordResponse["status"],
): RunEvent | undefined => {
  const terminals = events.filter(isTerminalEvent);
  const matching = terminals.filter((event) =>
    terminalMatchesRecordStatus(event, status),
  );
  return matching.at(-1) ?? terminals.at(-1);
};
