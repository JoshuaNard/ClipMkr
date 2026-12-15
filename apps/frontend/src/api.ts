import { useEffect, useRef } from "react";
import { useOutletContext } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { Asset, Job, Project, Health } from "./domain";

export function apiError(payload: unknown, status: number) {
  const detail = (payload as { detail?: unknown })?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join(", ");
  if (status === 413) return "The file is too large for this studio.";
  return "The studio could not complete the request (" + status + ").";
}
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
): Promise<T> {
  const response = await fetch("/api" + path, {
    method,
    ...(body !== undefined
      ? {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {}),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || result === null)
    throw new Error(apiError(result, response.status));
  return result as T;
}

export function useStudioData() {
  const client = useQueryClient();
  const assets = useQuery({
    queryKey: ["assets"],
    queryFn: () => api<Asset[]>("/assets"),
    refetchInterval: (q) =>
      q.state.data?.some((a) => a.status === "processing") ? 2500 : 30000,
  });
  const projects = useQuery({
    queryKey: ["projects"],
    queryFn: () => api<Project[]>("/projects"),
  });
  const jobs = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api<Job[]>("/jobs"),
    refetchInterval: 5000,
  });
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/health"),
    refetchInterval: 10000,
  });

  // Planning can create projects and import clips from outside the browser.
  // Observe both event updates and the polling fallback, including fast jobs
  // which may have finished before the first queue snapshot.
  const finished = useRef(new Set<string>());
  useEffect(() => {
    if (!jobs.data) return;
    const next = new Set(
      jobs.data
        .filter(
          (j) =>
            j.kind === "plan" &&
            ["succeeded", "failed", "cancelled"].includes(j.status),
        )
        .map((j) => j.id + j.updated_at),
    );
    if ([...next].some((key) => !finished.current.has(key))) {
      void client.invalidateQueries({ queryKey: ["assets"] });
      void client.invalidateQueries({ queryKey: ["projects"] });
    }
    finished.current = next;
  }, [jobs.data, client]);

  useEffect(() => {
    const events = new EventSource("/api/events");
    events.onmessage = (event) => {
      const next = JSON.parse(event.data) as Job[];
      client.setQueryData(["jobs"], next);
      const assets = client.getQueryData<Asset[]>(["assets"]);
      if (
        assets?.some(
          (a) =>
            a.status === "processing" &&
            next.some(
              (j) =>
                j.asset_id === a.id &&
                ["succeeded", "failed", "cancelled"].includes(j.status),
            ),
        )
      ) {
        void client.invalidateQueries({ queryKey: ["assets"] });
      }
    };
    return () => events.close();
  }, [client]);
  const all = [assets, projects, jobs, health];
  return {
    assets: assets.data ?? [],
    projects: projects.data ?? [],
    jobs: jobs.data ?? [],
    health: health.data,
    error: all.find((q) => q.error)?.error?.message,
    loading: all.some((q) => q.isPending),
    reload: () => client.invalidateQueries(),
  };
}
export const useStudio = () =>
  useOutletContext<ReturnType<typeof useStudioData>>();
