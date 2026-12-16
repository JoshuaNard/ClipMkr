import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowRight,
  CheckCheck,
  ChevronRight,
  Clock3,
  Film,
  FolderClosed,
  LibraryBig,
  ListFilter,
  ListVideo,
  Plus,
  Search,
  SlidersHorizontal,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api, useStudio } from "./api";
import {
  active,
  bytes,
  date,
  duration,
  time,
  outputs,
  type Project,
  type SearchHit,
} from "./domain";
import { AssetCard, Empty, Heading, JobRow, NewEdit, Thumb } from "./common";
import { Button } from "./components/ui/button";
import { DropArea, ImportButton } from "./upload";
import { TimelineArt } from "./visual";

function ProjectList({ items }: { items: Project[] }) {
  const { assets } = useStudio();
  if (!items.length)
    return (
      <Empty icon={FolderClosed} title="No projects yet">
        Save your first edit to pick it up here.
      </Empty>
    );
  return items.map((p) => (
    <Link key={p.id} to={"/edit/" + p.id} className="project row">
      <Thumb
        asset={assets.find((a) => a.id === p.timeline.clips[0]?.asset_id)}
      />
      <div className="flex-1 min-w-0">
        <strong className="truncate block">{p.name}</strong>
        <p>
          {date(p.updated_at)} · v{p.version}
        </p>
      </div>
      <span>{time(duration(p.timeline.clips))}</span>
      <ChevronRight size={16} />
    </Link>
  ));
}

function JobList({ limit, category }: { limit?: number; category?: string }) {
  const { jobs } = useStudio();
  const shown = jobs
    .filter(
      (j) =>
        !category ||
        category === "all" ||
        (category === "active" ? active(j) : j.kind === category),
    )
    .slice(0, limit);
  return shown.length ? (
    shown.map((j) => <JobRow job={j} key={j.id} />)
  ) : (
    <Empty icon={ListVideo} title="No jobs here">
      Track uploads, prompt edits and renders as they run.
    </Empty>
  );
}

function PanelTitle({ name, to }: { name: string; to: string }) {
  return (
    <div className="panel-title">
      <h2>{name}</h2>
      <Button asChild variant="link" size="sm">
        <Link aria-label={"View all " + name.toLowerCase()} to={to}>
          View all <ArrowRight />
        </Link>
      </Button>
    </div>
  );
}

export function Dashboard() {
  const { projects, assets, jobs } = useStudio();
  const cards = [
    [
      LibraryBig,
      "Media files",
      assets.filter((a) => a.status === "ready").length,
      "/media",
    ],
    [FolderClosed, "Projects", projects.length, "/projects"],
    [Clock3, "Active jobs", jobs.filter(active).length, "/jobs"],
    [
      CheckCheck,
      "Exports",
      jobs.filter((j) => j.kind === "render" && j.status === "succeeded")
        .length,
      "/jobs?kind=render",
    ],
  ] as const;
  return (
    <>
      <section className="hero">
        <TimelineArt />
        <div className="relative">
          <div className="eyebrow">Editing workspace</div>
          <h1>Start a new edit</h1>
          <p>Describe an edit or build your own timeline.</p>
          <div className="row flex-wrap">
            <Button asChild>
              <Link to="/create">
                <Plus />
                Create edit
              </Link>
            </Button>
            <ImportButton secondary />
          </div>
        </div>
      </section>
      <section className="stats" aria-label="Overview">
        {cards.map(([Icon, label, count, path]) => (
          <Link className="panel" to={path} key={label}>
            <Icon />
            <span>{label}</span>
            <strong>{count}</strong>
          </Link>
        ))}
      </section>
      <div className="columns">
        <section className="panel">
          <PanelTitle name="Recent projects" to="/projects" />
          <ProjectList items={projects.slice(0, 4)} />
        </section>
        <section className="panel">
          <PanelTitle name="Job activity" to="/jobs" />
          <JobList limit={4} />
        </section>
      </div>
      <section className="panel">
        <PanelTitle name="Recent media" to="/media" />
        {assets.length ? (
          <div className="asset-grid recent">
            {assets.slice(0, 5).map((a) => (
              <AssetCard key={a.id} asset={a} />
            ))}
          </div>
        ) : (
          <DropArea />
        )}
      </section>
    </>
  );
}

export function Projects({ choose = false }: { choose?: boolean }) {
  const { projects } = useStudio();
  return (
    <>
      <Heading
        title={choose ? "Timeline editor" : "Projects"}
        detail={
          choose
            ? "Choose a project to edit its timeline."
            : "Open a saved edit to make changes or render a new version."
        }
      >
        <NewEdit />
      </Heading>
      <section className="panel">
        <ProjectList items={projects} />
      </section>
    </>
  );
}
export function Library() {
  const { assets, health } = useStudio();
  const [search, setSearch] = useState("");
  const [kind, setKind] = useState("all");
  const navigate = useNavigate();
  const query = search.trim();
  const spoken = useQuery({
    queryKey: ["search", query],
    queryFn: () => api<SearchHit[]>("/search?q=" + encodeURIComponent(query)),
    enabled: query.length >= 2,
    select: (hits) => hits.filter((h) => h.text),
  });
  const visible = assets.filter(
    (a) =>
      (kind === "all" || a.kind === kind) &&
      a.name.toLowerCase().includes(search.trim().toLowerCase()),
  );
  return (
    <>
      <Heading
        title="Media library"
        detail={assets.length + " files in your local collection"}
      >
        <NewEdit />
      </Heading>
      <DropArea limit={health?.max_upload} />
      <div className="row filters">
        <label className="search">
          <Search size={16} />
          <input
            type="search"
            aria-label="Search media"
            placeholder="Search file names and speech"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <ListFilter size={16} className="ml-auto" />
        <select
          value={kind}
          aria-label="Filter by type"
          onChange={(e) => setKind(e.target.value)}
        >
          <option value="all">All media</option>
          <option value="video">Video</option>
          <option value="audio">Audio</option>
        </select>
      </div>
      {!!spoken.data?.length && (
        <section className="panel spoken" aria-label="Spoken matches">
          <h2>Said in your footage</h2>
          {spoken.data.map((hit, i) => (
            <Link key={i} className="row" to={"/create?asset=" + hit.asset_id}>
              <span className="muted tabular-nums">{time(hit.start)}</span>
              <span className="flex-1 min-w-0">“{hit.text}”</span>
              <span className="muted truncate">{hit.name}</span>
            </Link>
          ))}
        </section>
      )}
      {visible.length ? (
        <div className="asset-grid">
          {visible.map((a) => (
            <AssetCard
              key={a.id}
              asset={a}
              onAdd={() => navigate("/create?asset=" + a.id)}
            />
          ))}
        </div>
      ) : (
        <Empty
          icon={Film}
          title={assets.length ? "No matching media" : "Your library is empty"}
        >
          {assets.length
            ? "Try another file name or filter."
            : "Import a video or soundtrack to start editing."}
        </Empty>
      )}
    </>
  );
}
export function Jobs() {
  const [kind, setKind] = useState(() =>
    new URLSearchParams(location.search).get("kind") === "render"
      ? "render"
      : "all",
  );
  return (
    <>
      <Heading
        title="Job queue"
        detail="Follow imports, review prompt edits and download finished renders."
      >
        <select
          value={kind}
          aria-label="Filter jobs"
          onChange={(e) => setKind(e.target.value)}
        >
          <option value="all">All jobs</option>
          <option value="active">Active</option>
          <option value="plan">Prompt edits</option>
          <option value="render">Renders</option>
          <option value="import">Imports</option>
        </select>
      </Heading>
      <section className="panel">
        <JobList category={kind} />
      </section>
    </>
  );
}
export function SettingsPage() {
  const { health } = useStudio();
  const [defaults, setDefaults] = useState(
    localStorage.getItem("clipmkr-output") ?? "1080x1920",
  );
  return (
    <>
      <Heading title="Settings" detail="Studio preferences for this browser." />
      <section className="panel settings">
        <h2 className="row">
          <SlidersHorizontal size={17} /> Editing defaults
        </h2>
        <label>
          New project resolution
          <select
            value={defaults}
            onChange={(event) => {
              localStorage.setItem("clipmkr-output", event.target.value);
              setDefaults(event.target.value);
            }}
          >
            {outputs.map(([w, h, name]) => (
              <option value={w + "x" + h} key={w + "x" + h}>
                {name} · {w} × {h}
              </option>
            ))}
          </select>
        </label>
        <h2>Local system</h2>
        {health && (
          <dl>
            {[
              ["Worker", health.worker_online ? "Online" : "Offline"],
              [
                "Media storage",
                bytes(health.storage_used) +
                  " / " +
                  bytes(health.storage_limit),
              ],
              ["Upload limit", bytes(health.max_upload) + " per file"],
            ].map(([k, v]) => (
              <div className="row justify-between" key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        )}
      </section>
    </>
  );
}
