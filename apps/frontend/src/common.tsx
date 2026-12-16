import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownToLine,
  ArrowUpRight,
  Check,
  CircleAlert,
  Film,
  FileMusic,
  LoaderCircle,
  Play,
  Plus,
  RotateCw,
  X,
  type LucideIcon,
} from "lucide-react";
import { api, useStudio } from "./api";
import { active, date, time, type Asset, type Job } from "./domain";
import { Button } from "./components/ui/button";
import { ApproveButton, RightsPanel } from "./release";

export function Heading({
  title,
  detail,
  children,
}: {
  title: string;
  detail?: string;
  children?: ReactNode;
}) {
  return (
    <section className="heading">
      <div>
        <h1>{title}</h1>
        {detail && <p>{detail}</p>}
      </div>
      <div className="row flex-wrap">{children}</div>
    </section>
  );
}
export function NewEdit() {
  return (
    <Button asChild>
      <Link to="/create">
        <Plus />
        New edit
      </Link>
    </Button>
  );
}
export function Empty({
  icon: Icon,
  title,
  children,
}: {
  icon: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty">
      <Icon aria-hidden="true" />
      <strong>{title}</strong>
      <p>{children}</p>
    </div>
  );
}
export function Dialog({
  label,
  children,
  close,
}: {
  label: string;
  children: ReactNode;
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={label}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="panel">
        <div className="row">
          <h2 className="flex-1 truncate">{label}</h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label="Close preview"
            onClick={close}
          >
            <X />
          </Button>
        </div>
        {children}
      </div>
    </dialog>
  );
}

export function Thumb({ asset }: { asset?: Asset }) {
  if (asset?.status === "ready" && asset.kind === "video")
    return (
      <img
        className="thumb"
        loading="lazy"
        alt=""
        src={"/api/assets/" + asset.id + "/thumbnail"}
      />
    );
  const Icon =
    asset?.status === "processing"
      ? LoaderCircle
      : asset?.status === "failed"
        ? CircleAlert
        : asset?.kind === "audio"
          ? FileMusic
          : Film;
  return (
    <span className="thumb">
      <Icon className={asset?.status === "processing" ? "animate-spin" : ""} />
    </span>
  );
}
function AssetActions({ asset }: { asset: Asset }) {
  const client = useQueryClient();
  const { jobs } = useStudio();
  const transcribe = useMutation({
    mutationFn: () => api<Job>("/assets/" + asset.id + "/transcribe", "POST"),
    onSuccess: () => client.invalidateQueries({ queryKey: ["jobs"] }),
  });
  const navigate = useNavigate();
  const shorts = useMutation({
    mutationFn: () => api("/assets/" + asset.id + "/shorts", "POST", {}),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["projects"] });
      navigate("/projects");
    },
  });
  const autoEdit = useMutation({
    mutationFn: () =>
      api<Job>("/prompts", "POST", {
        prompt: "30-second highlight edit",
        source: null,
        soundtrack_id: null,
        asset_ids: [asset.id],
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
        render: true,
      }),
    onSuccess: (job) => {
      void client.invalidateQueries({ queryKey: ["jobs"] });
      navigate("/create?job=" + job.id);
    },
  });
  const running = jobs.some(
    (j) => j.kind === "transcribe" && j.asset_id === asset.id && active(j),
  );
  const long = asset.kind === "video" && (asset.duration ?? 0) > 30;
  if (!asset.has_audio && !long) return null;
  return (
    <div className="row flex-wrap mt-4">
      {long && (
        <Button
          size="sm"
          disabled={!asset.analyzed || autoEdit.isPending}
          title="Build and render one 30-second edit from the best moments"
          onClick={() => autoEdit.mutate()}
        >
          Auto edit
        </Button>
      )}
      {long && (
        <Button
          size="sm"
          variant="secondary"
          disabled={!asset.analyzed || shorts.isPending}
          title={
            asset.analyzed
              ? "Create three 30-second vertical projects from the loudest moments"
              : "Upload again to analyze scenes"
          }
          onClick={() => shorts.mutate()}
        >
          Make shorts
        </Button>
      )}
      {asset.has_audio && (
        <Button
          variant="secondary"
          size="sm"
          disabled={running || transcribe.isPending}
          onClick={() => transcribe.mutate()}
        >
          {running
            ? "Transcribing…"
            : asset.transcribed
              ? "Transcribe again"
              : "Transcribe speech"}
        </Button>
      )}
      {(transcribe.error ?? shorts.error ?? autoEdit.error) && (
        <p className="error" role="alert">
          {(transcribe.error ?? shorts.error ?? autoEdit.error)?.message}
        </p>
      )}
    </div>
  );
}
export function AssetCard({
  asset: a,
  onAdd,
}: {
  asset: Asset;
  onAdd?: (a: Asset) => void;
}) {
  const [preview, setPreview] = useState(false);
  const ready = a.status === "ready";
  return (
    <div className="asset-card">
      <button
        className="asset-preview"
        disabled={!ready}
        aria-label={"Preview " + a.name}
        onClick={() => setPreview(true)}
      >
        <Thumb asset={a} />
        {ready && (
          <>
            <span>{time(a.duration ?? 0)}</span>
            <Play className="play" fill="currentColor" />
          </>
        )}
      </button>
      <div className="row">
        <div className="min-w-0 flex-1">
          <strong className="block truncate" title={a.name}>
            {a.name}
          </strong>
          {a.error ? (
            <p className="error">{a.error}</p>
          ) : (
            <p>
              {ready
                ? a.kind === "video"
                  ? a.width + " × " + a.height
                  : "Audio"
                : a.status === "processing"
                  ? "Analyzing…"
                  : "Import failed"}
            </p>
          )}
        </div>
        {ready && onAdd && (
          <Button
            size="icon"
            variant="secondary"
            aria-label={"Add " + a.name}
            title={"Add " + a.name}
            onClick={() => onAdd(a)}
          >
            <Plus />
          </Button>
        )}
      </div>
      {preview && (
        <Dialog label={a.name} close={() => setPreview(false)}>
          {a.kind === "video" ? (
            <video
              controls
              autoPlay
              playsInline
              src={"/api/assets/" + a.id + "/file"}
            />
          ) : (
            <audio controls autoPlay src={"/api/assets/" + a.id + "/file"} />
          )}
          <p>Source preview requires a browser-compatible codec.</p>
          <AssetActions asset={a} />
          <RightsPanel asset={a} />
          {a.provenance && (
            <div className="mt-4 break-words">
              <strong>{a.provenance.title}</strong>
              <p>
                {[
                  a.provenance.source,
                  a.provenance.creator,
                  a.provenance.license,
                  a.provenance.permission,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              {a.provenance.url.startsWith("https://") && (
                <Button variant="link" asChild className="px-0">
                  <a href={a.provenance.url} target="_blank" rel="noreferrer">
                    View source <ArrowUpRight />
                  </a>
                </Button>
              )}
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}
export const downloadUrl = (id: string) =>
  "/api/jobs/" + id + "/file?download=true";
export function Download({ job }: { job: Job }) {
  return (
    <Button asChild>
      <a href={downloadUrl(job.id)} download>
        <ArrowDownToLine />
        Download MP4
      </a>
    </Button>
  );
}
export function JobRow({
  job,
  detail = false,
}: {
  job: Job;
  detail?: boolean;
}) {
  const { projects, assets } = useStudio();
  const [show, setShow] = useState(false);
  const client = useQueryClient();
  const change = useMutation({
    mutationFn: (action: "cancel" | "retry") =>
      api<Job>("/jobs/" + job.id + "/" + action, "POST"),
    onSuccess: () => client.invalidateQueries(),
  });
  const render = job.kind === "render";
  const plan = job.kind === "plan";
  const title = plan
    ? job.plan?.spec.subject || "Prompt edit"
    : render
      ? (projects.find((p) => p.id === job.project_id)?.name ?? "Render")
      : (assets.find((a) => a.id === job.asset_id)?.name ?? "Import");
  const Icon = active(job)
    ? LoaderCircle
    : job.status === "succeeded"
      ? Check
      : CircleAlert;
  const status =
    job.status === "succeeded"
      ? "Complete"
      : job.status.charAt(0).toUpperCase() + job.status.slice(1);
  return (
    <div className={"job " + job.status}>
      <div className="row">
        <Icon
          className={"status-icon " + (active(job) ? "animate-spin" : "")}
        />
        <div className="flex-1 min-w-0">
          {plan && !detail ? (
            <Link
              to={"/create?job=" + job.id}
              className="block truncate hover:underline"
              title={title}
            >
              {title}
            </Link>
          ) : (
            <strong className="block truncate" title={title}>
              {title}
            </strong>
          )}
          <p>
            {plan
              ? "Prompt edit"
              : render
                ? "Render • v" + job.version
                : job.kind === "transcribe"
                  ? "Transcription"
                  : "Import"}{" "}
            · {date(job.created_at)}
          </p>
        </div>
        <span className="status">
          {job.status === "running" ? Math.floor(job.progress) + "%" : status}
        </span>
        {active(job) ? (
          <Button
            variant="ghost"
            size="icon"
            disabled={change.isPending}
            title="Cancel job"
            aria-label={"Cancel " + title}
            onClick={() => change.mutate("cancel")}
          >
            <X />
          </Button>
        ) : job.status === "failed" || job.status === "cancelled" ? (
          <Button
            size="sm"
            variant="secondary"
            disabled={change.isPending}
            onClick={() => change.mutate("retry")}
          >
            <RotateCw />
            Retry
          </Button>
        ) : plan && !detail ? (
          <Button asChild variant="secondary" size="sm">
            <Link to={"/create?job=" + job.id}>Review</Link>
          </Button>
        ) : render ? (
          <>
            {job.status === "succeeded" && <ApproveButton job={job} />}
            <Button
              variant="secondary"
              size="icon"
              aria-label={"Preview " + title}
              title="Preview"
              onClick={() => setShow(true)}
            >
              <Play />
            </Button>
            <Button variant="ghost" size="icon" asChild>
              <a
                href={downloadUrl(job.id)}
                aria-label={"Download " + title}
                title="Download MP4"
                download
              >
                <ArrowDownToLine />
              </a>
            </Button>
          </>
        ) : null}
      </div>
      {job.status === "running" && (
        <progress
          max={100}
          value={job.progress}
          aria-label={"Progress for " + title}
        />
      )}
      {(job.error || change.error) && (
        <p role="alert" className="error">
          {change.error?.message ?? job.error}
        </p>
      )}
      {show && (
        <Dialog
          label={title + " • v" + job.version}
          close={() => setShow(false)}
        >
          <video
            autoPlay
            controls
            playsInline
            src={"/api/jobs/" + job.id + "/file"}
          />
          <Download job={job} />
        </Dialog>
      )}
    </div>
  );
}
