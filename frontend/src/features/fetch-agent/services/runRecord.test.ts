import { describe, expect, it } from "vitest";

import type { RunEvent, RunRecordResponse } from "../types";
import {
  orderedUniqueEvents,
  selectAuthoritativeTerminal,
} from "./runRecord";

const event = (
  eventId: string,
  eventType: RunEvent["event_type"],
  status: RunEvent["status"],
  timestamp: string,
): RunEvent => ({
  event_id: eventId,
  run_id: "11111111-1111-4111-8111-111111111111",
  timestamp,
  event_type: eventType,
  stage: "run",
  status,
  message: "公开事件",
});

describe("run record terminal selection", () => {
  it("orders events, keeps the latest duplicate, and selects the terminal matching record status", () => {
    const completed = event(
      "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
      "run.completed",
      "completed",
      "2026-08-01T08:00:03Z",
    );
    const failed = event(
      "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
      "run.failed",
      "failed",
      "2026-08-01T08:00:02Z",
    );
    const duplicate = {
      ...completed,
      timestamp: "2026-08-01T08:00:04Z",
      message: "较新的重复终态",
    };

    const events = orderedUniqueEvents([completed, failed, duplicate]);

    expect(events.map((item) => item.event_id)).toEqual([
      failed.event_id,
      completed.event_id,
    ]);
    expect(events.at(-1)?.message).toBe("较新的重复终态");
    expect(selectAuthoritativeTerminal(events, "failed")).toBe(failed);
    expect(selectAuthoritativeTerminal(
      events,
      "completed" satisfies RunRecordResponse["status"],
    )).toBe(duplicate);
  });
});
