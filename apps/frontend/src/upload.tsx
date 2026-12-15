import { useEffect, useRef, useState, type ReactNode } from "react";
import { create } from "zustand";
import { useQueryClient } from "@tanstack/react-query";
import { Check, CircleAlert, Upload, X } from "lucide-react";
import { apiError } from "./api";
import { bytes, type Asset } from "./domain";
import { Button } from "./components/ui/button";

const accepted =
  ".mp4,.mov,.m4v,.webm,.mkv,.avi,.mp3,.wav,.flac,.ogg,.oga,.ogv,.opus,.aac,.aiff,.aif,.m4a";

function upload(file: File, onProgress: (n: number) => void) {
  return new Promise<Asset>((resolve, reject) => {
    const req = new XMLHttpRequest();
    req.open("POST", "/api/assets");
    req.responseType = "json";
    req.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    req.onload = () =>
      req.status >= 200 && req.status < 300
        ? resolve(req.response)
        : reject(new Error(apiError(req.response, req.status)));
    req.onerror = () => reject(new Error("Upload interrupted. Try again."));
    const data = new FormData();
    data.set("file", file);
    req.send(data);
  });
}
type OnUpload = (asset: Asset) => void;
type UploadState = {
  add: (files: FileList | File[], onUploaded?: OnUpload) => void;
  pending: { file: File; onUploaded?: OnUpload }[];
  current: { name: string; progress: number } | null;
  errors: string[];
  completed: number;
};
const useUploads = create<UploadState>((set) => ({
  pending: [],
  current: null,
  errors: [],
  completed: 0,
  add: (files, onUploaded) => {
    if (files.length === 0) return;
    set((state) => ({
      pending: [
        ...state.pending,
        ...Array.from(files, (file) => ({ file, onUploaded })),
      ],
      completed: state.current ? state.completed : 0,
    }));
    void advance();
  },
}));
async function advance() {
  const { current, pending } = useUploads.getState();
  if (current || !pending.length) return;
  const [{ file, onUploaded }, ...rest] = pending;
  const update = (progress: number) =>
    useUploads.setState({ current: { name: file.name, progress } });
  useUploads.setState({ pending: rest });
  update(0);
  try {
    if (
      !accepted
        .split(",")
        .includes("." + file.name.split(".").pop()?.toLowerCase())
    )
      throw new Error("Choose a supported audio or video file.");
    if (file.size === 0) throw new Error("This file is empty.");
    const asset = await upload(file, update);
    onUploaded?.(asset);
    useUploads.setState((s) => ({ completed: s.completed + 1 }));
  } catch (e) {
    useUploads.setState((s) => ({
      errors: [
        ...s.errors,
        file.name + " • " + (e instanceof Error ? e.message : "Upload failed"),
      ],
    }));
  } finally {
    useUploads.setState({ current: null });
    void advance();
  }
}
export function ImportButton({
  children = "Import media",
  secondary = false,
  soundtrack = false,
  onUploaded,
}: {
  children?: ReactNode;
  secondary?: boolean;
  soundtrack?: boolean;
  onUploaded?: OnUpload;
}) {
  const input = useRef<HTMLInputElement>(null);
  const add = useUploads((s) => s.add);
  return (
    <>
      <input
        type="file"
        ref={input}
        multiple={!soundtrack}
        accept={
          soundtrack
            ? ".mp3,.wav,.flac,.ogg,.oga,.opus,.aac,.aiff,.aif,.m4a"
            : accepted
        }
        className="hidden"
        aria-label={
          soundtrack ? "Select soundtrack file" : "Select media files"
        }
        onChange={(event) => {
          if (event.target.files) add(event.target.files, onUploaded);
          event.target.value = "";
        }}
      />
      <Button
        type="button"
        variant={secondary ? "secondary" : "default"}
        onClick={() => input.current?.click()}
      >
        <Upload />
        {children}
      </Button>
    </>
  );
}
export const useUploading = () =>
  useUploads((state) => !!state.current || state.pending.length > 0);
export function UploadStatus() {
  const { current, pending, errors, completed } = useUploads();
  useEffect(() => {
    if (current || errors.length || !completed) return;
    const timeout = setTimeout(
      () => useUploads.setState({ completed: 0 }),
      4000,
    );
    return () => clearTimeout(timeout);
  }, [current, errors.length, completed]);
  if (!current && !errors.length && !completed) return null;
  return (
    <aside role="status" className="uploads panel">
      <div className="row">
        {current ? (
          <Upload />
        ) : errors.length ? (
          <CircleAlert />
        ) : (
          <Check className="green" />
        )}
        <strong className="min-w-0 flex-1 truncate">
          {current
            ? "Uploading " + current.name
            : completed + " file" + (completed === 1 ? "" : "s") + " uploaded"}
        </strong>
        {current ? (
          <span>{current.progress}%</span>
        ) : (
          <Button
            variant="ghost"
            size="icon"
            aria-label="Dismiss uploads"
            onClick={() => useUploads.setState({ completed: 0, errors: [] })}
          >
            <X />
          </Button>
        )}
      </div>
      {current && (
        <progress
          value={current.progress}
          max="100"
          aria-label="Upload progress"
        />
      )}
      {pending.length > 0 && <p>{pending.length} more in queue</p>}
      {errors.map((error, i) => (
        <p className="error" key={i}>
          {error}
        </p>
      ))}
    </aside>
  );
}
export function useUploadRefresh() {
  const client = useQueryClient();
  useEffect(
    () =>
      useUploads.subscribe((state, prev) => {
        if (state.completed > prev.completed) void client.invalidateQueries();
      }),
    [client],
  );
}
export function DropArea({ limit }: { limit?: number }) {
  const add = useUploads((s) => s.add);
  const [drag, setDrag] = useState(false);
  return (
    <section
      className={"drop-area " + (drag ? "drag" : "")}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes("Files")) return;
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        add(e.dataTransfer.files);
      }}
    >
      <Upload size={22} />
      <div>
        <strong>Drop video or audio here</strong>
        <p>
          Multiple files supported{" "}
          {limit ? "• " + bytes(limit) + " per file" : ""}
        </p>
      </div>
      <ImportButton secondary>Browse files</ImportButton>
    </section>
  );
}
