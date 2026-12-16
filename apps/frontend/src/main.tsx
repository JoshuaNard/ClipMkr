import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  BrowserRouter,
  Route,
  Routes,
  NavLink,
  Link,
  Outlet,
  useLocation,
} from "react-router-dom";
import {
  Aperture,
  ArrowDownUp,
  ChevronDown,
  ClipboardCheck,
  FolderClosed,
  HardDrive,
  LayoutGrid,
  LibraryBig,
  LoaderCircle,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Radio,
  Scissors,
  Settings,
  SlidersHorizontal,
  SquareChartGantt,
  Send,
  Tags,
  X,
  type LucideIcon,
} from "lucide-react";
import { useStudioData } from "./api";
import { active, bytes } from "./domain";
import { UploadStatus, useUploadRefresh } from "./upload";
import { Button } from "./components/ui/button";
import { Dashboard, Library, Projects, Jobs, SettingsPage } from "./pages";
import { Editor } from "./editor";
import { CreateEdit } from "./create";
import { ApprovalsPage, BrandsPage } from "./release";
import "@fontsource-variable/inter";
import "./style.css";

const client = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 2000 } },
});
const primary: [string, string, LucideIcon][] = [
  ["/", "Overview", LayoutGrid],
  ["/create", "Create Edit", Scissors],
  ["/media", "Media Library", LibraryBig],
  ["/projects", "Projects", FolderClosed],
  ["/edit", "Timeline Editor", SlidersHorizontal],
  ["/jobs", "Job Queue", ArrowDownUp],
  ["/approvals", "Approvals", ClipboardCheck],
  ["/brands", "Brands & Accounts", Tags],
];
const planned: [string, LucideIcon][] = [
  ["Live Monitoring", Radio],
  ["Publishing", Send],
  ["Analytics", SquareChartGantt],
];

function Layout() {
  const data = useStudioData();
  useUploadRefresh();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [compact, setCompact] = useState(false);
  const [future, setFuture] = useState(false);
  useEffect(() => {
    setOpen(false);
    window.scrollTo(0, 0);
  }, [pathname]);
  const { health, loading, error, jobs } = data;
  const count = jobs.filter(active).length;
  const title =
    primary.find(
      ([path]) => path === pathname || pathname.startsWith(path + "/"),
    )?.[1] ?? "Settings";
  return (
    <div
      className={
        "app " + (open ? "mobile-open " : "") + (compact ? "compact" : "")
      }
    >
      {open && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => setOpen(false)}
        />
      )}
      <aside className="sidebar">
        <div className="brand">
          <Link to="/">
            <img src="/clip.svg" width={30} height={30} alt="" />
            <span>ClipMkr</span>
          </Link>
          <Button
            variant="ghost"
            size="icon"
            className="only-mobile ml-auto"
            aria-label="Close navigation"
            onClick={() => setOpen(false)}
          >
            <X />
          </Button>
        </div>
        <nav aria-label="Main">
          <h2>Workspace</h2>
          {primary.map(([path, label, Icon]) => (
            <NavLink key={path} to={path} title={label} end={path === "/"}>
              <Icon />
              <span>{label}</span>
              {path === "/jobs" && count > 0 && <small>{count}</small>}
            </NavLink>
          ))}
          <button
            className="future"
            aria-expanded={future}
            onClick={() => setFuture(!future)}
          >
            Planned tools <ChevronDown size={15} />
          </button>
          {future &&
            planned.map(([name, Icon]) => (
              <div className="planned" key={name} aria-disabled="true">
                <Icon />
                {name}
              </div>
            ))}
        </nav>
        <div className="rail-end">
          {health && (
            <div className="storage">
              <span className="row">
                <HardDrive /> Local storage
              </span>
              <progress
                value={health.storage_used}
                max={health.storage_limit}
                aria-label="Storage used"
              />
              <p>
                {bytes(health.storage_used)} of {bytes(health.storage_limit)}
              </p>
            </div>
          )}
          <NavLink to="/settings" title="Settings">
            <Settings />
            <span>Settings</span>
          </NavLink>
        </div>
      </aside>
      <div className="workspace">
        <header>
          <Button
            className="only-mobile"
            variant="ghost"
            size="icon"
            aria-label="Open navigation"
            onClick={() => setOpen(true)}
          >
            <Menu />
          </Button>
          <Button
            className="only-desktop"
            variant="ghost"
            size="icon"
            aria-label="Toggle sidebar"
            onClick={() => setCompact(!compact)}
          >
            {compact ? <PanelLeftOpen /> : <PanelLeftClose />}
          </Button>
          <span className="crumb">Studio</span>
          <span className="crumb text-zinc-600">/</span>
          <span>{title}</span>
          <Link to="/jobs" className="worker ml-auto">
            <i className={health?.worker_online ? "online" : ""} />
            {health?.worker_online
              ? "Worker online"
              : health
                ? "Worker offline"
                : "Connecting"}
          </Link>
        </header>
        <main>
          {error && (
            <div role="alert" className="notice row">
              Could not refresh the studio. {error}
              <Button variant="secondary" onClick={() => data.reload()}>
                Retry
              </Button>
            </div>
          )}
          {loading ? (
            <div className="row justify-center py-24" role="status">
              <LoaderCircle className="animate-spin" />
              Loading studio…
            </div>
          ) : (
            <Outlet context={data} />
          )}
        </main>
      </div>
      <UploadStatus />
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Dashboard />} />
            <Route path="media" element={<Library />} />
            <Route path="create" element={<CreateEdit />} />
            <Route path="projects" element={<Projects />} />
            <Route path="edit" element={<Projects choose />} />
            <Route path="edit/:id" element={<Editor />} />
            <Route path="jobs" element={<Jobs />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="approvals" element={<ApprovalsPage />} />
            <Route path="brands" element={<BrandsPage />} />
            <Route
              path="*"
              element={
                <div className="row">
                  <Aperture /> Page unavailable{" "}
                  <Link to="/">Return to studio</Link>
                </div>
              }
            />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
