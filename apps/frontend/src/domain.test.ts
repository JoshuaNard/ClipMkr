import { describe, it, expect } from "vitest";
import {
  moveClip,
  duration,
  emptyDraft,
  time,
  validate,
  type Asset,
  type Clip,
} from "./domain";
import { apiError } from "./api";
const video: Asset = {
  id: "a",
  name: "Film",
  kind: "video",
  status: "ready",
  duration: 300,
  width: 1920,
  height: 1080,
  has_audio: false,
  size: 10,
  error: null,
  created_at: "2026-01-01",
};
const audio: Asset = { ...video, id: "b", kind: "audio" };
const clip: Clip = { asset_id: "a", start: 0, end: 5, fit: "cover" };
const timeline = {
  ...emptyDraft().timeline,
  clips: [clip],
  soundtrack_id: audio.id,
};
describe("edit decisions", () => {
  it("defaults to full HD vertical and allows drafts without clips", () => {
    const { timeline: t } = emptyDraft();
    expect([t.width, t.height]).toEqual([1080, 1920]);
    expect(validate(t, [])).toBeNull();
  });
  it("moves repeated assets by index and preserves the original", () => {
    const items = [clip, { ...clip, start: 2 }, { ...clip, start: 3 }];
    const reordered = moveClip(items, 0, 2);
    expect(reordered.map((c) => c.start)).toEqual([2, 3, 0]);
    expect(items[0].start).toBe(0);
    expect(moveClip(items, -1, 1)).toBe(items);
    expect(duration(reordered)).toBe(10);
  });
  it.each([
    [-1, 1],
    [2, 1],
    [1, 1.09],
    [Number.NaN, 1],
    [1, 301],
  ])("rejects bad trim %s to %s", (start, end) => {
    expect(
      validate({ ...timeline, clips: [{ ...clip, start, end }] }, [
        video,
        audio,
      ]),
    ).toContain("in and out");
  });
  it("handles fractional, minimally long edits", () => {
    expect(
      validate({ ...timeline, clips: [{ ...clip, start: 1.2, end: 1.3 }] }, [
        video,
        audio,
      ]),
    ).toBeNull();
  });
  it("checks processing status and media type", () => {
    expect(
      validate(timeline, [{ ...video, status: "processing" }, audio]),
    ).toContain("ready video");
    expect(
      validate({ ...timeline, soundtrack_id: video.id }, [video, audio]),
    ).toContain("ready audio");
  });
  it("limits duration and count", () => {
    expect(
      validate({ ...timeline, clips: Array(13).fill({ ...clip, end: 300 }) }, [
        video,
        audio,
      ]),
    ).toContain("one hour");
    expect(
      validate({ ...timeline, clips: Array(51).fill(clip) }, [video, audio]),
    ).toContain("50");
  });
  it("includes hours for long videos", () => {
    expect(time(3601.1)).toBe("01:00:01");
  });
  it("displays API errors without raw request bodies", () => {
    expect(
      apiError({ detail: [{ msg: "Out of range", input: "private" }] }, 422),
    ).toBe("Out of range");
    expect(apiError({ detail: "Update conflict" }, 409)).toBe(
      "Update conflict",
    );
  });
});
