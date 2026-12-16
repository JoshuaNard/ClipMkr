import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { Outlet, Route, Routes } from "react-router-dom";
import { StaticRouter } from "react-router-dom/server";
import { describe, expect, it } from "vitest";
import { CreateEdit } from "./create";
import { Editor } from "./editor";
import { type Asset, type Job, type Project } from "./domain";

const stamp = "2026-01-05T02:00:00Z";
const clip: Asset = {
  id: "clip",
  name: "Play.mp4",
  kind: "video",
  status: "ready",
  duration: 7,
  width: 1080,
  height: 1920,
  has_audio: true,
  size: 2000,
  error: null,
  created_at: stamp,
};
const song: Asset = { ...clip, id: "song", kind: "audio", name: "Track.wav" };
const project: Project = {
  id: "draft",
  name: "Game edit",
  version: 1,
  created_at: stamp,
  updated_at: stamp,
  timeline: {
    clips: [{ asset_id: clip.id, start: 1, end: 6, fit: "cover" }],
    style: "cinematic",
    captions: [{ start: 0.5, end: 1.5, text: "Tatum for three" }],
    soundtrack_id: song.id,
    width: 1080,
    height: 1920,
    source_volume: 0.2,
    music_volume: 0.8,
  },
};
const plan: Job = {
  id: "plan",
  kind: "plan",
  status: "succeeded",
  created_at: stamp,
  updated_at: stamp,
  progress: 100,
  error: null,
  project_id: project.id,
  version: 1,
  asset_id: null,
  plan: {
    request: {
      prompt: "Edit of Jayson Tatum against the Wizards",
      source: "local",
      soundtrack_id: song.id,
      asset_ids: [],
      timezone: "UTC",
    },
    spec: {
      subject: "Jayson Tatum",
      opponent: "Wizards",
      event_date: "2026-01-04",
      song: null,
      source: "local",
      style: "cinematic",
      duration: 5,
    },
    messages: ["Matched by filename."],
    matched: 1,
    beats: 8,
  },
};

function page(
  location: string,
  job: Job = plan,
  assets: Asset[] = [clip, song],
) {
  const client = new QueryClient();
  client.setQueryData(["sources"], ["local", "commons", "team"]);
  const data = {
    assets,
    jobs: [job],
    projects: [project],
    health: { worker_online: true },
  };
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <StaticRouter location={location}>
        <Routes>
          <Route element={<Outlet context={data} />}>
            <Route path="create" element={<CreateEdit />} />
            <Route path="edit/:id" element={<Editor />} />
          </Route>
        </Routes>
      </StaticRouter>
    </QueryClientProvider>,
  );
}
describe("prompt edit", () => {
  it("offers available sources, an uploaded song and the manual route", () => {
    const ui = page("/create");
    expect(ui).toContain("Wikimedia Commons");
    expect(ui).toContain("All online sources");
    expect(ui).toContain('value="team"');
    expect(ui).toContain("Track.wav");
    expect(ui).toContain('href="/create?manual=1"');
  });
  it("restores the request and shows the specific game and resulting project", () => {
    const ui = page("/create?job=plan");
    expect(ui).toContain(plan.plan!.request.prompt);
    expect(ui).toContain("2026-01-04");
    expect(ui).toContain("Matched by filename.");
    expect(ui).toContain('href="/edit/draft"');
  });
  it("waits for both imported video and audio before opening the editor", () => {
    for (const assets of [
      [clip],
      [song],
      [clip, { ...song, status: "processing" as const }],
    ]) {
      const ui = page("/create?job=plan", plan, assets);
      expect(ui).toContain("Loading timeline");
      expect(ui).not.toContain('href="/edit/draft"');
    }
  });
  it("displays missing media and retry controls without linking a draft", () => {
    const ui = page("/create?job=plan", {
      ...plan,
      status: "failed",
      project_id: null,
      error: "Missing song",
    });
    expect(ui).toContain("Missing song");
    expect(ui).toContain("Retry");
    expect(ui).not.toContain("Open timeline");
  });
  it("uses the saved style and never treats a plan as an export", () => {
    const ui = page("/edit/draft");
    expect(ui).toContain('value="cinematic" selected=""');
    expect(ui).toContain("Render MP4");
    expect(ui).not.toContain("/api/jobs/plan/file");
  });
  it("shows editable captions and a volume for the selected clip", () => {
    const ui = page("/edit/draft");
    expect(ui).toContain('aria-label="Caption 1"');
    expect(ui).toContain('value="Tatum for three"');
    expect(ui).toContain('aria-label="Selected clip volume"');
    expect(ui).toContain("Replace from transcripts");
  });
});
