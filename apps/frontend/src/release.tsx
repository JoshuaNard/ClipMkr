import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, ClipboardCheck, ShieldCheck, Tags } from "lucide-react";
import { api, useStudio } from "./api";
import { Dialog, Empty, Heading } from "./common";
import { Button } from "./components/ui/button";
import {
  date,
  platforms,
  type Account,
  type Approval,
  type Asset,
  type Brand,
  type Claim,
  type Destination,
  type Job,
  type Rights,
  type Timeline,
} from "./domain";

export const useBrands = () =>
  useQuery({ queryKey: ["brands"], queryFn: () => api<Brand[]>("/brands") });
const useAccounts = () =>
  useQuery({
    queryKey: ["accounts"],
    queryFn: () => api<Account[]>("/accounts"),
  });

function useSave<T>(keys: string[], send: (body: T) => Promise<unknown>) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSuccess: () =>
      Promise.all(
        keys.map((key) => client.invalidateQueries({ queryKey: [key] })),
      ),
  });
}

const form = (e: FormEvent<HTMLFormElement>) => {
  e.preventDefault();
  return new FormData(e.currentTarget);
};

export function BrandsPage() {
  const brands = useBrands();
  const accounts = useAccounts();
  const addBrand = useSave(["brands"], (b: Partial<Brand>) =>
    api("/brands", "POST", b),
  );
  const removeBrand = useSave(["brands", "accounts"], (id: string) =>
    api("/brands/" + id, "DELETE"),
  );
  const addAccount = useSave(["accounts"], (a: Partial<Account>) =>
    api("/accounts", "POST", a),
  );
  const route = useSave(["accounts"], (a: Account) =>
    api("/accounts/" + a.id, "PUT", {
      platform: a.platform,
      handle: a.handle,
      brand_id: a.brand_id,
    }),
  );
  const error =
    addBrand.error ?? removeBrand.error ?? addAccount.error ?? route.error;
  return (
    <>
      <Heading
        title="Brands & accounts"
        detail="Brands set a watermark and caption colour. Each account routes to one brand. Accounts hold no passwords and nothing is uploaded yet."
      />
      {error && (
        <div className="notice" role="alert">
          {error.message}
        </div>
      )}
      <div className="release-grid">
        <section className="panel settings">
          <h2 className="row">
            <Tags size={17} /> Brands
          </h2>
          {brands.data?.map((b) => (
            <div className="row list-row" key={b.id}>
              <span
                className="swatch"
                style={{ background: "#" + b.caption_color }}
              />
              <strong className="flex-1 truncate">{b.name}</strong>
              <span className="muted truncate">{b.watermark}</span>
              <Button
                variant="ghost"
                size="sm"
                onClick={() => removeBrand.mutate(b.id)}
              >
                Remove
              </Button>
            </div>
          ))}
          <form
            className="stack"
            onSubmit={(e) => {
              const data = form(e);
              addBrand.mutate({
                name: String(data.get("name")),
                watermark: String(data.get("watermark")) || null,
                caption_color: String(data.get("color")).slice(1),
              });
              e.currentTarget.reset();
            }}
          >
            <input name="name" required maxLength={60} placeholder="Name" />
            <input
              name="watermark"
              maxLength={60}
              placeholder="Watermark, e.g. @handle"
            />
            <label className="row">
              Caption colour
              <input name="color" type="color" defaultValue="#ffffff" />
            </label>
            <Button type="submit" size="sm">
              Add brand
            </Button>
          </form>
        </section>
        <section className="panel settings">
          <h2>Accounts</h2>
          {accounts.data?.map((a) => (
            <div className="row list-row" key={a.id}>
              <strong className="flex-1 truncate">
                {a.handle} · {a.platform}
              </strong>
              <select
                aria-label={"Brand for " + a.handle}
                value={a.brand_id ?? ""}
                onChange={(e) =>
                  route.mutate({ ...a, brand_id: e.target.value || null })
                }
              >
                <option value="">No brand</option>
                {brands.data?.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.name}
                  </option>
                ))}
              </select>
            </div>
          ))}
          <form
            className="stack"
            onSubmit={(e) => {
              const data = form(e);
              addAccount.mutate({
                platform: data.get("platform") as Account["platform"],
                handle: String(data.get("handle")),
                brand_id: String(data.get("brand")) || null,
              });
              e.currentTarget.reset();
            }}
          >
            <select name="platform" aria-label="Platform">
              {platforms.map((p) => (
                <option key={p}>{p}</option>
              ))}
            </select>
            <input
              name="handle"
              required
              pattern="@?[\w.\-]{1,100}"
              placeholder="@handle"
            />
            <select name="brand" aria-label="Brand">
              <option value="">No brand</option>
              {brands.data?.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.name}
                </option>
              ))}
            </select>
            <Button type="submit" size="sm">
              Add account
            </Button>
          </form>
        </section>
      </div>
    </>
  );
}

export function BrandSelect({
  timeline,
  edit,
}: {
  timeline: Timeline;
  edit: (patch: Partial<Timeline>) => void;
}) {
  const brands = useBrands();
  return (
    <label>
      Brand
      <select
        value={timeline.brand?.id ?? ""}
        onChange={(e) => {
          const b = brands.data?.find((b) => b.id === e.target.value);
          edit({
            brand: b
              ? {
                  id: b.id,
                  name: b.name,
                  watermark: b.watermark,
                  caption_color: b.caption_color,
                }
              : null,
          });
        }}
      >
        <option value="">No brand</option>
        {timeline.brand &&
          !brands.data?.some((b) => b.id === timeline.brand?.id) && (
            <option value={timeline.brand.id}>{timeline.brand.name}</option>
          )}
        {brands.data?.map((b) => (
          <option key={b.id} value={b.id}>
            {b.name}
          </option>
        ))}
      </select>
    </label>
  );
}

export function RightsPanel({ asset }: { asset: Asset }) {
  const accounts = useAccounts();
  const claims = useQuery({
    queryKey: ["claims"],
    queryFn: () => api<Claim[]>("/claims"),
  });
  const save = useSave(["assets", "approvals"], (r: Rights) =>
    api("/assets/" + asset.id + "/rights", "PUT", r),
  );
  const claim = useSave(["claims", "approvals"], (c: Partial<Claim>) =>
    c.id
      ? api("/claims/" + c.id, "PUT", { status: c.status })
      : api("/claims", "POST", c),
  );
  const r = asset.rights;
  const mine = claims.data?.filter((c) => c.asset_id === asset.id) ?? [];
  return (
    <div className="rights">
      <h3 className="row">
        <ShieldCheck size={16} /> Rights
      </h3>
      <form
        className="stack"
        onSubmit={(e) => {
          const data = form(e);
          save.mutate({
            basis: data.get("basis") as Rights["basis"],
            holder: String(data.get("holder")),
            platforms: data.getAll("platforms") as Rights["platforms"],
            accounts: [],
            expires: String(data.get("expires")) || null,
            note: String(data.get("note")),
          });
        }}
      >
        <select
          name="basis"
          aria-label="Rights basis"
          defaultValue={r?.basis ?? "owned"}
        >
          <option value="owned">I own it</option>
          <option value="licensed">Licensed</option>
          <option value="explicitly_authorized">Written permission</option>
          <option value="public_domain">Public domain</option>
        </select>
        <input
          name="holder"
          required
          maxLength={120}
          placeholder="Rights holder"
          defaultValue={r?.holder ?? asset.provenance?.creator ?? ""}
        />
        <fieldset className="row flex-wrap">
          <legend className="muted">Allowed platforms (none = all)</legend>
          {platforms.map((p) => (
            <label key={p} className="row">
              <input
                type="checkbox"
                name="platforms"
                value={p}
                defaultChecked={r?.platforms.includes(p)}
              />
              {p}
            </label>
          ))}
        </fieldset>
        <label>
          Expires
          <input name="expires" type="date" defaultValue={r?.expires ?? ""} />
        </label>
        <input
          name="note"
          maxLength={500}
          placeholder="Licence reference or note"
          defaultValue={r?.note ?? ""}
        />
        <Button type="submit" size="sm" disabled={save.isPending}>
          {r ? "Update rights" : "Record rights"}
        </Button>
        {save.isSuccess && <p role="status">Saved.</p>}
      </form>
      <h3>Claims</h3>
      {mine.map((c) => (
        <div className="row list-row" key={c.id}>
          <span className="flex-1">
            {c.claimant}
            {c.account_id &&
              " · " + accounts.data?.find((a) => a.id === c.account_id)?.handle}
          </span>
          <select
            aria-label={"Status of claim by " + c.claimant}
            value={c.status}
            onChange={(e) =>
              claim.mutate({
                id: c.id,
                status: e.target.value as Claim["status"],
              })
            }
          >
            <option value="open">Open</option>
            <option value="released">Released</option>
            <option value="upheld">Upheld</option>
          </select>
        </div>
      ))}
      <form
        className="row"
        onSubmit={(e) => {
          const data = form(e);
          claim.mutate({
            asset_id: asset.id,
            claimant: String(data.get("claimant")),
          });
          e.currentTarget.reset();
        }}
      >
        <input
          name="claimant"
          required
          maxLength={120}
          placeholder="Claimant"
          className="flex-1"
        />
        <Button type="submit" size="sm" variant="secondary">
          Record claim
        </Button>
      </form>
      {(save.error ?? claim.error) && (
        <p className="error" role="alert">
          {(save.error ?? claim.error)?.message}
        </p>
      )}
    </div>
  );
}

export function ApproveButton({ job }: { job: Job }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
        <ClipboardCheck />
        Approve
      </Button>
      {open && (
        <Dialog label="Approve export" close={() => setOpen(false)}>
          <ApproveForm job={job} done={() => setOpen(false)} />
        </Dialog>
      )}
    </>
  );
}

function ApproveForm({ job, done }: { job: Job; done: () => void }) {
  const destinations = useQuery({
    queryKey: ["destinations", job.id],
    queryFn: () => api<Destination[]>("/jobs/" + job.id + "/destinations"),
  });
  const [account, setAccount] = useState("");
  const approve = useSave(["approvals"], (body: object) =>
    api("/approvals", "POST", body),
  );
  const chosen = destinations.data?.find((d) => d.account.id === account);
  return (
    <form
      className="stack approve"
      onSubmit={(e) => {
        const data = form(e);
        const when = String(data.get("when"));
        approve.mutate(
          {
            job_id: job.id,
            account_id: account,
            title: String(data.get("title")),
            description: String(data.get("description")),
            scheduled_at: when ? new Date(when).toISOString() : null,
            confirm: data.get("confirm") === "on",
          },
          { onSuccess: done },
        );
      }}
    >
      <h2>Approve this exact export</h2>
      <p>
        The approval covers this file, one account and the text below. Change
        any of them and you will need to approve again. Nothing is uploaded
        until publishing is enabled.
      </p>
      {destinations.data?.length === 0 && (
        <p className="error">Add an account under Brands & accounts first.</p>
      )}
      <select
        required
        aria-label="Destination account"
        value={account}
        onChange={(e) => setAccount(e.target.value)}
      >
        <option value="">Choose an account</option>
        {destinations.data?.map((d) => (
          <option key={d.account.id} value={d.account.id}>
            {d.account.handle} · {d.account.platform}
            {d.routed ? " · brand route" : ""}
            {d.problems.length ? " · blocked" : ""}
          </option>
        ))}
      </select>
      {chosen?.problems.map((p) => (
        <p className="error" key={p}>
          {p}
        </p>
      ))}
      <input name="title" required maxLength={100} placeholder="Title" />
      <textarea name="description" maxLength={5000} placeholder="Description" />
      <label>
        Schedule (optional)
        <input name="when" type="datetime-local" />
      </label>
      <label className="row">
        <input type="checkbox" name="confirm" required />I reviewed this export
        and hold the rights to post it on this account.
      </label>
      {approve.error && (
        <p className="error" role="alert">
          {approve.error.message}
        </p>
      )}
      <Button
        type="submit"
        disabled={!chosen || !!chosen.problems.length || approve.isPending}
      >
        Approve
      </Button>
    </form>
  );
}

export function ApprovalsPage() {
  const { projects, jobs } = useStudio();
  const accounts = useAccounts();
  const approvals = useQuery({
    queryKey: ["approvals"],
    queryFn: () => api<Approval[]>("/approvals"),
  });
  const revoke = useSave(["approvals"], (id: string) =>
    api("/approvals/" + id + "/revoke", "POST"),
  );
  const days = new Map<string, Approval[]>();
  for (const a of approvals.data ?? []) {
    const day = a.scheduled_at
      ? new Date(a.scheduled_at).toLocaleDateString(undefined, {
          weekday: "long",
          month: "long",
          day: "numeric",
        })
      : "Unscheduled";
    days.set(day, [...(days.get(day) ?? []), a]);
  }
  return (
    <>
      <Heading
        title="Approvals"
        detail="Approved exports by scheduled date. Approvals are rechecked against rights, claims and project versions every time you open this page."
      />
      {!approvals.data?.length && (
        <Empty icon={CalendarDays} title="Nothing approved yet">
          Approve a finished render from the job queue or editor.
        </Empty>
      )}
      {[...days].map(([day, list]) => (
        <section className="panel approvals" key={day}>
          <h2>{day}</h2>
          {list.map((a) => {
            const job = jobs.find((j) => j.id === a.job_id);
            const project = projects.find((p) => p.id === job?.project_id);
            const account = accounts.data?.find((x) => x.id === a.account_id);
            return (
              <div className="approval" key={a.id}>
                <div className="row">
                  <strong className="flex-1 truncate">{a.title}</strong>
                  <span
                    className={
                      "status " +
                      (a.status === "revoked"
                        ? "cancelled"
                        : a.valid
                          ? "succeeded"
                          : "failed")
                    }
                  >
                    {a.status === "revoked"
                      ? "Revoked"
                      : a.valid
                        ? "Ready"
                        : "Needs attention"}
                  </span>
                  {a.status === "approved" && (
                    <Button
                      size="sm"
                      variant="ghost"
                      onClick={() => revoke.mutate(a.id)}
                    >
                      Revoke
                    </Button>
                  )}
                </div>
                <p className="muted">
                  {account ? account.handle + " · " + account.platform : ""}
                  {project ? " · " + project.name + " v" + job?.version : ""}
                  {a.scheduled_at ? " · " + date(a.scheduled_at) : ""}
                </p>
                {a.problems.map((p) => (
                  <p className="error" key={p}>
                    {p}
                  </p>
                ))}
              </div>
            );
          })}
        </section>
      ))}
    </>
  );
}
