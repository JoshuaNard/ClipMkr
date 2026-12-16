import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Link,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import {
  ArrowDown,
  ArrowUp,
  Captions as CaptionsIcon,
  Film,
  GripVertical,
  Mic2,
  Music2,
  Play,
  Plus,
  Save,
  Trash2,
  Video,
} from "lucide-react";
import { api, useStudio } from "./api";
import {
  active,
  duration,
  emptyDraft,
  moveClip,
  outputs,
  time,
  validate,
  type Asset,
  type Caption,
  type Clip,
  type Draft,
  type Job,
  type Project,
  type Timeline,
} from "./domain";
import { Button } from "./components/ui/button";
import { Download, Empty, JobRow, Thumb } from "./common";
import { ImportButton } from "./upload";
import { BrandSelect } from "./release";

export function Editor() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const { projects, assets } = useStudio();
  const project = projects.find((p) => p.id === id);
  const initial = assets.find(
    (a) => a.status === "ready" && a.id === params.get("asset"),
  );
  if (id && !project)
    return (
      <div className="notice">
        Could not find this project. <Link to="/projects">Open projects</Link>
      </div>
    );
  return (
    <EditForm
      key={id ?? initial?.id ?? "new"}
      project={project}
      initial={initial}
    />
  );
}

const makeClip = (a: Asset): Clip => ({
  asset_id: a.id,
  start: 0,
  end: a.duration ?? 0,
  fit: "cover",
});
function newDraft(initial?: Asset): Draft {
  const d = emptyDraft();
  const preset = outputs.find(
    ([w, h]) => w + "x" + h === localStorage.getItem("clipmkr-output"),
  );
  if (preset) {
    d.timeline.width = preset[0];
    d.timeline.height = preset[1];
  }
  if (initial?.kind === "video") d.timeline.clips = [makeClip(initial)];
  else if (initial?.kind === "audio") d.timeline.soundtrack_id = initial.id;
  return d;
}
// Preserve unfinished work when visiting the queue or library during an edit.
const drafts = new Map<string, { draft: Draft; version?: number }>();

function EditForm({
  project,
  initial,
}: {
  project?: Project;
  initial?: Asset;
}) {
  const { assets, jobs, health } = useStudio();
  const key = project?.id ?? initial?.id ?? "new";
  const [saved, setSaved] = useState(project);
  const [draft, setDraft] = useState<Draft>(
    () =>
      drafts.get(key)?.draft ??
      (project
        ? { name: project.name, timeline: project.timeline }
        : newDraft(initial)),
  );
  const [selected, select] = useState(0);
  const [search, setSearch] = useState("");
  const [drag, setDrag] = useState<number | null>(null);
  const [showResult, setShowResult] = useState(true);
  const client = useQueryClient();
  const navigate = useNavigate();
  const { name, timeline: t } = draft;
  const { clips } = t;
  const chosen = clips[selected];
  const selectedAsset = assets.find((a) => a.id === chosen?.asset_id);
  const assetsByName = assets.filter((a) =>
    a.name.toLowerCase().includes(search.trim().toLowerCase()),
  );
  const job = jobs.find(
    (j) => j.kind === "render" && saved && j.project_id === saved.id,
  );
  const dirty = !saved || name !== saved.name || t !== saved.timeline;
  const stale =
    !!project &&
    (drafts.get(key)?.version ?? saved?.version) !== project.version;
  const invalid = validate(t, assets);
  const result =
    showResult &&
    job?.status === "succeeded" &&
    job.version === saved?.version &&
    !dirty
      ? job
      : null;
  const update = (patch: Partial<Draft>) => {
    const next = { ...draft, ...patch };
    drafts.set(key, {
      draft: next,
      version: drafts.get(key)?.version ?? saved?.version,
    });
    setDraft(next);
    setShowResult(false);
  };
  const edit = (patch: Partial<Timeline>) =>
    update({ timeline: { ...t, ...patch } });
  const patchClip = (patch: Partial<Clip>) =>
    edit({
      clips: clips.map((clip, i) =>
        i === selected ? { ...clip, ...patch } : clip,
      ),
    });
  function add(a: Asset) {
    if (a.kind === "audio") edit({ soundtrack_id: a.id });
    else if (clips.length < 50) {
      edit({ clips: [...clips, makeClip(a)] });
      select(clips.length);
    }
  }
  function move(from: number, to: number) {
    edit({ clips: moveClip(clips, from, to) });
    select(to);
    setDrag(null);
  }
  const submit = useMutation({
    mutationFn: async (render: boolean) => {
      const payload = { name: name.trim() || "Untitled edit", timeline: t };
      const current = !saved
        ? await api<Project>("/projects", "POST", payload)
        : dirty
          ? await api<Project>("/projects/" + saved.id, "PUT", {
              ...payload,
              version: saved.version,
            })
          : saved;
      client.setQueryData<Project[]>(["projects"], (old) => [
        current,
        ...(old ?? []).filter((p) => p.id !== current.id),
      ]);
      drafts.delete(key);
      setSaved(current);
      setDraft({ name: current.name, timeline: current.timeline });
      if (render) {
        const queued = await api<Job>(
          "/projects/" + current.id + "/render",
          "POST",
          { version: current.version },
        );
        client.setQueryData<Job[]>(["jobs"], (old) => [
          queued,
          ...(old ?? []).filter((j) => j.id !== queued.id),
        ]);
        setShowResult(true);
      }
      return current;
    },
    onSuccess: (current) => {
      if (!project) navigate("/edit/" + current.id, { replace: true });
    },
  });
  const audio = assets.find((a) => a.id === t.soundtrack_id);
  const disabled = !!invalid || submit.isPending || stale;
  return (
    <>
      <div className="editor-title row">
        <input
          aria-label="Project name"
          maxLength={120}
          placeholder="Untitled edit"
          value={name}
          onChange={(e) => update({ name: e.target.value })}
          disabled={submit.isPending}
        />
        <p className="mr-auto">
          {saved
            ? "v" + saved.version + (dirty ? " • Unsaved" : " • Saved")
            : "New project"}
        </p>
        <Button
          variant="secondary"
          disabled={disabled || !dirty}
          onClick={() => submit.mutate(false)}
        >
          <Save />
          Save project
        </Button>
        <Button
          disabled={disabled || clips.length === 0 || !!(job && active(job))}
          onClick={() => submit.mutate(true)}
        >
          <Play />
          Render MP4
        </Button>
      </div>
      {stale && (
        <div className="notice" role="alert">
          A newer version exists.{" "}
          <Button
            variant="secondary"
            onClick={() => {
              drafts.delete(key);
              window.location.reload();
            }}
          >
            Discard draft and reload
          </Button>
        </div>
      )}
      {(invalid || submit.error) && (
        <div className="notice" role="alert">
          {invalid ?? submit.error?.message}
        </div>
      )}
      {!health?.worker_online && (
        <div className="notice">
          The worker is offline. New jobs will wait in the queue.
        </div>
      )}
      {job && (
        <div className="panel mb-4">
          <JobRow job={job} />
        </div>
      )}
      <fieldset disabled={submit.isPending} className="editor">
        <section className="panel bin">
          <div className="row justify-between">
            <h2>Media</h2>
            <ImportButton secondary>Import</ImportButton>
          </div>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Find media"
            aria-label="Find media"
          />
          <div className="bin-items">
            {!assetsByName.length && (
              <Empty
                icon={Film}
                title={assets.length ? "No matches" : "No media yet"}
              >
                Import video or audio to begin.
              </Empty>
            )}
            {assetsByName.map((a) => (
              <div key={a.id}>
                <button
                  className="bin-item row"
                  disabled={
                    a.status !== "ready" ||
                    (a.kind === "video" && clips.length >= 50)
                  }
                  title={a.name}
                  aria-label={"Add " + a.name}
                  onClick={() => add(a)}
                >
                  <Thumb asset={a} />
                  <span className="flex-1 min-w-0">
                    <strong className="truncate block">{a.name}</strong>
                    <span className="muted">
                      {a.status === "ready"
                        ? time(a.duration ?? 0) + " · " + a.kind
                        : a.status}
                    </span>
                  </span>
                  <Plus size={16} />
                </button>
                {a.error && <p className="error">{a.error}</p>}
              </div>
            ))}
          </div>
        </section>
        <section className="panel monitor">
          <div className="row justify-between">
            <h2>{result ? "Finished export" : "Source preview"}</h2>
            {result ? (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setShowResult(false)}
              >
                View source
              </Button>
            ) : (
              <span className="muted">
                {selectedAsset ? "Clip " + (selected + 1) : "No clip selected"}
              </span>
            )}
          </div>
          {result ? (
            <>
              <video
                key={result.id}
                playsInline
                controls
                src={"/api/jobs/" + result.id + "/file"}
              />
              <Download job={result} />
            </>
          ) : chosen && selectedAsset ? (
            <Source
              key={selectedAsset.id + "-" + selected}
              asset={selectedAsset}
              clip={chosen}
              timeline={t}
              patch={patchClip}
            />
          ) : (
            <Empty icon={Video} title="Add a video to the timeline">
              Select a video in Media to start editing.
            </Empty>
          )}
        </section>
        <section className="panel inspector">
          <h2>Export settings</h2>
          <label>
            Visual effects
            <select
              value={t.style ?? "clean"}
              onChange={(e) =>
                edit({ style: e.target.value as Timeline["style"] })
              }
            >
              <option value="clean">Clean • No effects</option>
              <option value="cinematic">Cinematic</option>
              <option value="punchy">Punchy</option>
            </select>
          </label>
          <label>
            Transitions
            <select
              value={t.transition ?? "cut"}
              onChange={(e) =>
                edit({ transition: e.target.value as Timeline["transition"] })
              }
            >
              <option value="cut">Straight cuts</option>
              <option value="flash">White flash</option>
              <option value="dip">Dip to black</option>
            </select>
          </label>
          <BrandSelect timeline={t} edit={edit} />
          <label>
            Format
            <select
              value={t.width + "x" + t.height}
              onChange={(e) => {
                const [width, height] = e.target.value.split("x").map(Number);
                edit({ width, height });
              }}
            >
              {outputs.map(([w, h, label]) => (
                <option key={w + "x" + h} value={w + "x" + h}>
                  {label} · {w} × {h}
                </option>
              ))}
            </select>
          </label>
          {chosen && (
            <label>
              Fit selected clip
              <select
                value={chosen.fit}
                onChange={(e) =>
                  patchClip({ fit: e.target.value as Clip["fit"] })
                }
              >
                <option value="cover">Fill • Center crop</option>
                <option value="contain">Fit • Black bars</option>
              </select>
              {chosen.fit === "cover" && !!chosen.focus?.length && (
                <span className="muted">
                  Follows the action.{" "}
                  <button
                    type="button"
                    className="underline"
                    onClick={() => patchClip({ focus: [] })}
                  >
                    Centre instead
                  </button>
                </span>
              )}
            </label>
          )}
          {chosen && (
            <Volume
              name="Selected clip"
              value={chosen.volume ?? 1}
              onChange={(volume) => patchClip({ volume })}
            />
          )}
          <div className="divider" />
          <h2>Audio mix</h2>
          <label>
            Soundtrack
            <select
              value={t.soundtrack_id ?? ""}
              onChange={(e) => edit({ soundtrack_id: e.target.value || null })}
            >
              <option value="">No music</option>
              {assets
                .filter((a) => a.kind === "audio" && a.status === "ready")
                .map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
            </select>
          </label>
          <Volume
            name="Source audio"
            value={t.source_volume}
            onChange={(source_volume) => edit({ source_volume })}
          />
          <Volume
            name="Music"
            value={t.music_volume}
            onChange={(music_volume) => edit({ music_volume })}
            disabled={!audio}
          />
          <p>Render to see effects and hear the full mix.</p>
        </section>
        <section className="panel timeline">
          <div className="row">
            <h2>Timeline</h2>
            <span className="muted">{clips.length} / 50 clips</span>
            <span className="ml-auto tabular-nums">
              {duration(clips).toFixed(2)} s
            </span>
          </div>
          {!clips.length && (
            <p className="timeline-tip">
              Add clips from Media. Drag or use the arrows to change their
              order.
            </p>
          )}
          {clips.map((clip, i) => {
            const a = assets.find((a) => a.id === clip.asset_id);
            return (
              <div
                key={i}
                className={
                  "row clip " + (!result && i === selected ? "selected" : "")
                }
                draggable={!submit.isPending}
                onDragStart={() => setDrag(i)}
                onDragEnd={() => setDrag(null)}
                onDragOver={(e) => {
                  if (drag !== null) e.preventDefault();
                }}
                onDrop={(e) => {
                  e.preventDefault();
                  if (drag !== null) move(drag, i);
                }}
              >
                <button
                  className="row flex-1 min-w-0"
                  onClick={() => {
                    select(i);
                    setShowResult(false);
                  }}
                >
                  <GripVertical size={16} />
                  <span>{i + 1}</span>
                  <Thumb asset={a} />
                  <strong className="truncate">{a?.name}</strong>
                  <span className="ml-auto muted tabular-nums">
                    {clip.start.toFixed(2)} – {clip.end.toFixed(2)} s
                  </span>
                </button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={"Move clip " + (i + 1) + " up"}
                  disabled={!i}
                  onClick={() => move(i, i - 1)}
                >
                  <ArrowUp />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={"Move clip " + (i + 1) + " down"}
                  disabled={i === clips.length - 1}
                  onClick={() => move(i, i + 1)}
                >
                  <ArrowDown />
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={"Remove clip " + (i + 1)}
                  onClick={() => {
                    edit({ clips: clips.filter((_, j) => i !== j) });
                    select(
                      Math.max(
                        0,
                        Math.min(
                          selected - (i < selected ? 1 : 0),
                          clips.length - 2,
                        ),
                      ),
                    );
                  }}
                >
                  <Trash2 />
                </Button>
              </div>
            );
          })}
          {audio && (
            <div className="row music-track">
              <Music2 size={16} />
              <strong className="truncate">{audio.name}</strong>
              <span className="ml-auto">
                {Math.round(t.music_volume * 100)}%
              </span>
              <Button
                variant="ghost"
                size="icon"
                aria-label="Remove soundtrack"
                onClick={() => edit({ soundtrack_id: null })}
              >
                <Trash2 />
              </Button>
            </div>
          )}
          <Captions timeline={t} edit={edit} />
        </section>
      </fieldset>
    </>
  );
}

function Captions({
  timeline,
  edit,
}: {
  timeline: Timeline;
  edit: (patch: Partial<Timeline>) => void;
}) {
  const captions = timeline.captions ?? [];
  const generate = useMutation({
    mutationFn: () => api<Caption[]>("/captions", "POST", timeline),
    onSuccess: (made) => edit({ captions: made }),
  });
  const change = (i: number, text: string | null) =>
    edit({
      captions:
        text === null
          ? captions.filter((_, j) => j !== i)
          : captions.map((c, j) => (j === i ? { ...c, text } : c)),
    });
  return (
    <div className="captions">
      <div className="row">
        <CaptionsIcon size={16} />
        <h2>Captions</h2>
        <span className="muted">{captions.length}</span>
        <Button
          variant="secondary"
          size="sm"
          className="ml-auto"
          disabled={!timeline.clips.length || generate.isPending}
          onClick={() => generate.mutate()}
        >
          {captions.length
            ? "Replace from transcripts"
            : "Add from transcripts"}
        </Button>
      </div>
      {generate.data?.length === 0 && (
        <p role="status">
          No transcribed speech in these cuts. Transcribe the clips in Media
          first.
        </p>
      )}
      {generate.error && (
        <p className="error" role="alert">
          {generate.error.message}
        </p>
      )}
      {captions.map((c, i) => (
        <div className="row caption" key={i}>
          <span className="muted tabular-nums">
            {c.start.toFixed(1)}–{c.end.toFixed(1)} s
          </span>
          <input
            aria-label={"Caption " + (i + 1)}
            maxLength={200}
            value={c.text}
            onChange={(e) => change(i, e.target.value)}
          />
          <Button
            variant="ghost"
            size="icon"
            aria-label={"Remove caption " + (i + 1)}
            onClick={() => change(i, null)}
          >
            <Trash2 />
          </Button>
        </div>
      ))}
    </div>
  );
}

function Volume({
  name,
  value,
  onChange,
  disabled = false,
}: {
  name: string;
  value: number;
  onChange: (v: number) => void;
  disabled?: boolean;
}) {
  return (
    <label className="volume">
      <span className="row">
        {name === "Music" ? <Music2 size={14} /> : <Mic2 size={14} />}
        {name}
        <span className="ml-auto">{Math.round(value * 100)}%</span>
      </span>
      <input
        type="range"
        aria-label={name + " volume"}
        min="0"
        max="100"
        value={Math.round(value * 100)}
        disabled={disabled}
        onChange={(e) => onChange(Number(e.target.value) / 100)}
      />
    </label>
  );
}

function Source({
  asset,
  clip,
  timeline,
  patch,
}: {
  asset: Asset;
  clip: Clip;
  timeline: Timeline;
  patch: (p: Partial<Clip>) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (video.current && Number.isFinite(clip.start))
      video.current.currentTime = Math.max(0, clip.start);
  }, [clip.start]);
  return (
    <>
      <div className="screen">
        {failed ? (
          <p>
            This browser could not decode the source. You can still trim by time
            and render an MP4.
          </p>
        ) : (
          <video
            ref={video}
            src={"/api/assets/" + asset.id + "/file"}
            controls
            playsInline
            style={{
              aspectRatio: timeline.width + "/" + timeline.height,
              objectFit: clip.fit,
            }}
            onLoadedMetadata={(e) => {
              e.currentTarget.currentTime = clip.start || 0;
            }}
            onError={() => setFailed(true)}
            onPlay={(e) => {
              const v = e.currentTarget;
              if (v.currentTime < clip.start || v.currentTime >= clip.end)
                v.currentTime = clip.start || 0;
            }}
            onTimeUpdate={(e) => {
              const v = e.currentTarget;
              if (!v.paused && v.currentTime >= clip.end) v.pause();
            }}
          />
        )}
      </div>
      <div className="trim row">
        {(["start", "end"] as const).map((point, i) => (
          <div key={point} className="min-w-0 flex-1">
            <label>
              {i ? "Out" : "In"} (seconds)
              <input
                type="number"
                min="0"
                max={asset.duration ?? undefined}
                step="any"
                value={Number.isFinite(clip[point]) ? clip[point] : ""}
                onChange={(e) => patch({ [point]: e.target.valueAsNumber })}
              />
            </label>
            <Button
              size="sm"
              variant="link"
              aria-label={"Set " + (i ? "out" : "in") + " point at playhead"}
              disabled={failed}
              onClick={() =>
                patch({
                  [point]: Math.min(
                    asset.duration ?? 0,
                    Number((video.current?.currentTime ?? 0).toFixed(3)),
                  ),
                })
              }
            >
              Set at playhead
            </Button>
          </div>
        ))}
      </div>
    </>
  );
}
