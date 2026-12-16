export type Asset = {
  id: string;
  name: string;
  kind: "video" | "audio" | null;
  status: "processing" | "ready" | "failed";
  duration: number | null;
  width: number | null;
  height: number | null;
  has_audio: boolean;
  size: number;
  error: string | null;
  created_at: string;
  analyzed?: boolean;
  transcribed?: boolean;
  rights?: Rights | null;
  provenance?: {
    source: string;
    title: string;
    url: string;
    creator: string;
    license: string;
    permission: string;
  } | null;
};
export type Clip = {
  asset_id: string;
  start: number;
  end: number;
  fit: "cover" | "contain";
  volume?: number;
  focus?: [number, number][];
};
export type SearchHit = {
  asset_id: string;
  name: string;
  start: number;
  end: number;
  text: string;
};
export type Caption = { start: number; end: number; text: string };
export type Timeline = {
  style?: EditStyle;
  captions?: Caption[];
  transition?: "cut" | "flash" | "dip";
  brand?: Omit<Brand, "created_at" | "updated_at"> | null;
  clips: Clip[];
  soundtrack_id: string | null;
  source_volume: number;
  music_volume: number;
  width: number;
  height: number;
};
export type EditStyle = "clean" | "cinematic" | "punchy";
export type PromptRequest = {
  prompt: string;
  source: string | null;
  soundtrack_id: string | null;
  asset_ids: string[];
  timezone: string;
  render?: boolean;
};
export type Plan = {
  request: PromptRequest;
  spec: {
    subject: string;
    opponent: string | null;
    event_date: string | null;
    source: string;
    song: string | null;
    style: EditStyle;
    duration: number;
  };
  messages: string[];
  matched: number;
  beats: number;
};
export type Draft = { name: string; timeline: Timeline };
export type Project = Draft & {
  id: string;
  version: number;
  created_at: string;
  updated_at: string;
};
export type Job = {
  id: string;
  kind: "render" | "import" | "plan" | "transcribe";
  plan?: Plan | null;
  project_id: string | null;
  asset_id: string | null;
  version: number | null;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  error: string | null;
  created_at: string;
  updated_at: string;
};
export type Health = {
  worker_online: boolean;
  storage_used: number;
  storage_limit: number;
  max_upload: number;
};
export const active = (job: Job) => ["queued", "running"].includes(job.status);
export function projectReady(project: Project, assets: Asset[]) {
  const ready = new Set(
    assets.filter((a) => a.status === "ready").map((a) => a.id),
  );
  const { clips, soundtrack_id } = project.timeline;
  return (
    clips.every((clip) => ready.has(clip.asset_id)) &&
    (!soundtrack_id || ready.has(soundtrack_id))
  );
}
export const outputs = [
  [1080, 1920, "9:16 • Vertical"],
  [720, 1280, "9:16 • Vertical"],
  [1920, 1080, "16:9 • Landscape"],
  [1080, 1080, "1:1 • Square"],
  [1080, 1350, "4:5 • Portrait"],
] as const;

export function emptyDraft(): Draft {
  return {
    name: "",
    timeline: {
      clips: [],
      soundtrack_id: null,
      source_volume: 1,
      music_volume: 0.3,
      width: 1080,
      height: 1920,
    },
  };
}
export function moveClip(clips: Clip[], from: number, to: number) {
  if (
    from === to ||
    Math.min(from, to) < 0 ||
    Math.max(from, to) >= clips.length
  )
    return clips;
  const result = [...clips];
  result.splice(to, 0, ...result.splice(from, 1));
  return result;
}
export const duration = (clips: Clip[]) =>
  clips.reduce((sum, c) => sum + c.end - c.start, 0);
export function validate(timeline: Timeline, assets: Asset[]) {
  const { clips, soundtrack_id } = timeline;
  if (clips.length > 50) return "Use up to 50 clips.";
  const ready = assets.filter((a) => a.status === "ready");
  for (const [i, c] of clips.entries()) {
    const asset = ready.find((a) => a.id === c.asset_id && a.kind === "video");
    if (!asset?.duration)
      return "Choose a ready video for clip " + (i + 1) + ".";
    if (
      !Number.isFinite(c.start) ||
      !Number.isFinite(c.end) ||
      c.start < 0 ||
      c.end > asset.duration ||
      c.end - c.start < 0.1 - 1e-9
    )
      return (
        "Check the in and out points for clip " +
        (i + 1) +
        ". Keep at least 0.1 seconds between 0 and " +
        asset.duration +
        " seconds."
      );
  }
  if (duration(clips) > 3600) return "Trim the timeline to one hour or less.";
  const blank = (timeline.captions ?? []).findIndex((c) => !c.text.trim());
  if (blank >= 0)
    return "Write text for caption " + (blank + 1) + " or remove it.";
  if (
    soundtrack_id &&
    !ready.some((a) => a.id === soundtrack_id && a.kind === "audio")
  )
    return "Choose a ready audio track.";
  return null;
}
export const bytes = (n: number) => {
  const units = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(
    units.length - 1,
    Math.floor(Math.log(Math.max(n, 1)) / Math.log(1024)),
  );
  return Number((n / 1024 ** i).toFixed(1)) + " " + units[i];
};
export const time = (n: number) => {
  if (!Number.isFinite(n) || n < 0) return "–:––";
  const seconds = Math.floor(n);
  return [
    ...(seconds >= 3600 ? [Math.floor(seconds / 3600)] : []),
    Math.floor(seconds / 60) % 60,
    seconds % 60,
  ]
    .map((v) => String(v).padStart(2, "0"))
    .join(":");
};
export const date = (iso: string) =>
  new Date(iso).toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
export const platforms = ["youtube", "tiktok", "instagram"] as const;
export type Platform = (typeof platforms)[number];
export type Brand = {
  id: string;
  name: string;
  watermark: string | null;
  caption_color: string;
  created_at?: string;
  updated_at?: string;
};
export type Account = {
  id: string;
  platform: Platform;
  handle: string;
  brand_id: string | null;
};
export type Rights = {
  basis: "owned" | "licensed" | "explicitly_authorized" | "public_domain";
  holder: string;
  platforms: Platform[];
  accounts: string[];
  expires: string | null;
  note: string;
};
export type Claim = {
  id: string;
  asset_id: string;
  account_id: string | null;
  claimant: string;
  detail: string;
  status: "open" | "released" | "upheld";
};
export type Approval = {
  id: string;
  job_id: string;
  account_id: string;
  export_sha256: string;
  title: string;
  description: string;
  scheduled_at: string | null;
  status: "approved" | "revoked";
  problems: string[];
  valid: boolean;
};
export type Destination = {
  account: Account;
  routed: boolean;
  problems: string[];
};
