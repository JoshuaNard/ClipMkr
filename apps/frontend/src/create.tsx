import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowRight,
  ChevronDown,
  Film,
  Globe,
  Music2,
  SlidersHorizontal,
  WandSparkles,
} from "lucide-react";
import { api, useStudio } from "./api";
import { Heading, JobRow, Thumb } from "./common";
import { Button } from "./components/ui/button";
import {
  active,
  duration,
  projectReady,
  time,
  type Job,
  type PromptRequest,
} from "./domain";
import { Editor } from "./editor";
import { ImportButton, useUploading } from "./upload";
import { TimelineArt } from "./visual";

const examples = [
  ["Player highlights", "Make a 20-second punchy edit of Payton Pritchard."],
  [
    "Last night's game",
    "Make me an edit of Jayson Tatum’s game last night against the Wizards, make sure to use the song Virginia Beach.",
  ],
];

function sourceLabel(name: string) {
  if (name === "local") return "My library";
  if (name === "commons") return "Wikimedia Commons";
  if (name === "online") return "All online sources";
  if (name === "auto") return "Automatic";
  return name;
}

export function CreateEdit() {
  const [params] = useSearchParams();
  const { jobs } = useStudio();
  if (params.has("asset") || params.has("manual")) return <Editor />;
  const id = params.get("job");
  const job = jobs.find((j) => j.kind === "plan" && j.id === id);
  if (id && !job) {
    return (
      <div className="notice">
        This prompt edit is unavailable.{" "}
        <Link to="/create">Start a new edit</Link>
      </div>
    );
  }
  return <PromptForm key={id} job={job} />;
}

function PromptForm({ job }: { job?: Job }) {
  const { assets, health } = useStudio();
  const client = useQueryClient();
  const [, setParams] = useSearchParams();
  const initial = job?.plan?.request;
  const [prompt, setPrompt] = useState(initial?.prompt ?? "");
  const [source, setSource] = useState(initial?.source ?? "");
  const [song, setSong] = useState(initial?.soundtrack_id ?? "");
  const [videos, setVideos] = useState(initial?.asset_ids ?? []);
  const [confirmed, setConfirmed] = useState(false);
  const [autoRender, setAutoRender] = useState(initial?.render ?? true);
  const uploading = useUploading();
  const sources = useQuery({
    queryKey: ["sources"],
    queryFn: () => api<string[]>("/sources"),
  });
  const choices =
    sources.data && sources.data.some((s) => s !== "local")
      ? [...new Set(["local", "online", ...sources.data])]
      : sources.data;
  const submit = useMutation({
    mutationFn: (data: PromptRequest) => api<Job>("/prompts", "POST", data),
    onSuccess: (queued) => {
      client.setQueryData<Job[]>(["jobs"], (old) =>
        old?.some((j) => j.id === queued.id) ? old : [queued, ...(old ?? [])],
      );
      setParams({ job: queued.id });
    },
  });
  const busy = submit.isPending || !!(job && active(job));
  const local = !source || source === "local";
  const track = assets.find((a) => a.id === song);
  const clips = assets.filter(
    (a) => a.kind === "video" && a.status === "ready",
  );
  const processing = assets.filter((a) => a.status === "processing");
  const blocked =
    busy ||
    uploading ||
    prompt.trim().length < 2 ||
    (!!song && (track?.status !== "ready" || track.kind !== "audio")) ||
    (!!videos.length && !confirmed) ||
    !choices ||
    (!!source && !choices.includes(source));

  return (
    <>
      <Heading
        title="Create edit"
        detail="Describe your cut, then review the timeline before rendering."
      >
        <Button asChild variant="secondary">
          <Link to="/create?manual=1">
            <SlidersHorizontal />
            Start manually
          </Link>
        </Button>
      </Heading>
      {!health?.worker_online && (
        <div className="notice">
          The worker is offline. Your edit will wait in the queue.
        </div>
      )}
      <div className="prompt-grid">
        <form
          className="panel brief"
          onSubmit={(e) => {
            e.preventDefault();
            if (blocked) return;
            submit.mutate({
              prompt: prompt.trim(),
              source: source || null,
              soundtrack_id: song || null,
              asset_ids: videos,
              timezone:
                Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
              render: autoRender,
            });
          }}
        >
          <fieldset disabled={busy} className="min-w-0">
            <label htmlFor="edit-prompt" className="row">
              <WandSparkles size={17} />
              Edit prompt
            </label>
            <textarea
              id="edit-prompt"
              required
              minLength={2}
              maxLength={1000}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="Make a 20-second cinematic edit of Payton Pritchard. Use the song Virginia Beach."
            />
            <div className="row flex-wrap">
              <span className="muted">Try</span>
              {examples.map(([title, value]) => (
                <button
                  key={title}
                  type="button"
                  className="example"
                  onClick={() => setPrompt(value)}
                >
                  {title}
                </button>
              ))}
              <span className="muted ml-auto tabular-nums">
                {prompt.length}/1000
              </span>
            </div>
            <div className="divider" />
            <label htmlFor="source" className="row">
              <Globe size={16} />
              Footage source
            </label>
            <select
              id="source"
              value={source}
              onChange={(e) => {
                setSource(e.target.value);
                if (e.target.value && e.target.value !== "local") {
                  setVideos([]);
                  setConfirmed(false);
                }
              }}
            >
              <option value="">Automatic · Follow prompt</option>
              {choices?.map((s) => (
                <option value={s} key={s}>
                  {sourceLabel(s)}
                </option>
              ))}
              {source && !choices?.includes(source) && (
                <option value={source}>{source} (unavailable)</option>
              )}
            </select>
            {sources.error && (
              <p className="error" role="alert">
                Could not load sources.{" "}
                <button
                  className="underline"
                  type="button"
                  onClick={() => sources.refetch()}
                >
                  Try again
                </button>
              </p>
            )}
            <p>
              {videos.length
                ? "Using only the clips you select below."
                : source === "local"
                  ? "Search filenames in your library only."
                  : !source
                    ? "Without a named source, we’ll check your library first. When more footage is needed, we’ll send the subject to authorized online sources and filter by opponent and date here."
                    : "Search only " +
                      sourceLabel(source) +
                      " using the subject. Opponent and date filters run here."}
            </p>
            <label htmlFor="song" className="row mt-6">
              <Music2 size={16} />
              Soundtrack
            </label>
            <div className="row mt-2">
              <select
                id="song"
                className="flex-1 min-w-0"
                value={song}
                onChange={(e) => setSong(e.target.value)}
              >
                <option value="">Match song from prompt</option>
                {assets
                  .filter((a) => a.kind === "audio" && a.status === "ready")
                  .map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name}
                    </option>
                  ))}
                {song &&
                  (track?.status !== "ready" || track.kind !== "audio") && (
                    <option value={song}>
                      {track?.name ?? "Loading soundtrack…"}
                    </option>
                  )}
              </select>
              <ImportButton
                secondary
                soundtrack
                onUploaded={(a) => setSong(a.id)}
              >
                Upload song
              </ImportButton>
            </div>
            {track &&
            (track.status === "failed" ||
              (track.status === "ready" && track.kind !== "audio")) ? (
              <p className="error" role="alert">
                {track.error ?? "Choose an audio file."}
              </p>
            ) : (
              <p>
                {song
                  ? "The selected file takes precedence over any song in the prompt."
                  : "Music comes from your library. Upload an authorized track or leave the song out for source audio."}
              </p>
            )}
            {local && (
              <details
                className="pick"
                open={!!initial?.asset_ids.length || undefined}
              >
                <summary className="row">
                  <Film size={16} />
                  Choose specific clips{" "}
                  <span className="muted ml-auto">
                    {videos.length ? videos.length + " selected" : "Optional"}
                  </span>
                  <ChevronDown size={16} />
                </summary>
                <p>
                  Choose up to 50 clips to skip filename matching. For automatic
                  matching, include the player, opponent and game date
                  (YYYY-MM-DD) in filenames.
                </p>
                <div className="choices">
                  {clips.map((a) => (
                    <label className="row" key={a.id}>
                      <input
                        type="checkbox"
                        checked={videos.includes(a.id)}
                        disabled={videos.length >= 50 && !videos.includes(a.id)}
                        onChange={(e) => {
                          setVideos(
                            e.target.checked
                              ? [...videos, a.id]
                              : videos.filter((id) => id !== a.id),
                          );
                          setConfirmed(false);
                        }}
                      />
                      <Thumb asset={a} />
                      <span className="flex-1 min-w-0 truncate" title={a.name}>
                        {a.name}
                      </span>
                      <span className="muted">{time(a.duration ?? 0)}</span>
                    </label>
                  ))}
                </div>
                <ImportButton secondary>Import clips</ImportButton>
                {!!videos.length && (
                  <label className="row mt-4">
                    <input
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => setConfirmed(e.target.checked)}
                    />
                    These clips match my request and I have permission to use
                    them.
                  </label>
                )}
              </details>
            )}
            {processing.length > 0 && (
              <p role="status">
                Analyzing {processing.map((a) => a.name).join(", ")}…
              </p>
            )}
            {submit.error && (
              <p role="alert" className="error">
                {submit.error.message}
              </p>
            )}
            <label className="row mt-6">
              <input
                type="checkbox"
                checked={autoRender}
                onChange={(e) => setAutoRender(e.target.checked)}
              />
              Render the MP4 as soon as the timeline is ready
            </label>
            <div className="row mt-6 flex-wrap">
              <span className="muted">9:16 · 1080 × 1920</span>
              <Button
                className="ml-auto"
                size="lg"
                type="submit"
                disabled={blocked}
              >
                {busy
                  ? "Building timeline…"
                  : job
                    ? "Build new timeline"
                    : "Build timeline"}{" "}
                <ArrowRight />
              </Button>
            </div>
          </fieldset>
        </form>
        {job?.plan ? (
          <PlanReview job={job} />
        ) : (
          <aside className="panel preview-guide">
            <div>
              <TimelineArt />
            </div>
            <h2>From prompt to timeline</h2>
            <p>
              Include a player, a game or an opponent. “Last night” uses your
              local date. We match source details and filenames, so check the
              results before rendering.
            </p>
            <p>
              Try “cinematic” for a slower edit or “punchy” for faster cuts. Add
              a song to time cuts to its rhythm.
            </p>
            <p>
              For an exact game, use filenames like{" "}
              <strong>Jayson Tatum Wizards YYYY-MM-DD.mp4</strong> or choose
              clips yourself.
            </p>
          </aside>
        )}
      </div>
    </>
  );
}

function PlanReview({ job }: { job: Job }) {
  const { assets, projects, jobs, reload } = useStudio();
  const rendered = jobs.find(
    (j) => j.kind === "render" && j.project_id === job.project_id,
  );
  const plan = job.plan!;
  const { spec } = plan;
  const project = projects.find((p) => p.id === job.project_id);
  const song = assets.find(
    (a) =>
      a.id === (project?.timeline.soundtrack_id ?? plan.request.soundtrack_id),
  );
  return (
    <aside className="panel plan" aria-label="Edit plan">
      <JobRow job={job} detail />
      <div className="plan-body">
        <h2>Submitted brief</h2>
        <dl>
          {[
            ["Subject", spec.subject],
            ["Opponent", spec.opponent],
            ["Game date", spec.event_date],
            [
              "Source",
              plan.request.asset_ids.length
                ? "Selected clips"
                : sourceLabel(spec.source),
            ],
            ["Soundtrack", song?.name ?? spec.song ?? "Source audio"],
            ["Effects", spec.style],
            ["Target", spec.duration + "s"],
            ["Matches", plan.matched],
            ["Beat markers", plan.beats],
          ].map(
            ([name, value]) =>
              value != null && (
                <div key={name} className="row justify-between">
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ),
          )}
        </dl>
        {plan.messages.map((m, i) => (
          <p key={i}>{m}</p>
        ))}
        {job.status === "succeeded" &&
          (project && projectReady(project, assets) ? (
            <>
              <div className="row my-4 overflow-hidden">
                {project.timeline.clips.slice(0, 5).map((clip, i) => (
                  <Thumb
                    key={i}
                    asset={assets.find((a) => a.id === clip.asset_id)}
                  />
                ))}
              </div>
              <p>
                {project.timeline.clips.length} cuts ·{" "}
                {duration(project.timeline.clips).toFixed(2)}s
              </p>
              {rendered && <JobRow job={rendered} />}
              <Button asChild className="w-full mt-4">
                <Link to={"/edit/" + project.id}>
                  Open timeline <ArrowRight />
                </Link>
              </Button>
            </>
          ) : (
            <p role="status">
              Loading timeline…{" "}
              <button className="underline" onClick={() => reload()}>
                Refresh
              </button>
            </p>
          ))}
        {job.status === "failed" && (
          <p>
            Upload missing media or adjust the brief, then build a new timeline.
            Retry runs the original request.
          </p>
        )}
      </div>
    </aside>
  );
}
