import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToStaticMarkup } from "react-dom/server";
import { Outlet, Route, Routes } from "react-router-dom";
import { StaticRouter } from "react-router-dom/server";
import { describe, expect, it } from "vitest";
import { ApprovalsPage, BrandsPage } from "./release";
import type { Account, Approval, Brand } from "./domain";

const brand: Brand = {
  id: "b",
  name: "Hoops",
  watermark: "@hoops",
  caption_color: "FFCC00",
};
const account: Account = {
  id: "a",
  platform: "tiktok",
  handle: "@hoops",
  brand_id: "b",
};
const approval: Approval = {
  id: "p",
  job_id: "j",
  account_id: "a",
  export_sha256: "x",
  title: "Game winner",
  description: "",
  scheduled_at: "2026-12-20T18:00:00Z",
  status: "approved",
  problems: ["Game.mp4: open claim by League."],
  valid: false,
};

function page(element: React.ReactNode) {
  const client = new QueryClient();
  client.setQueryData(["brands"], [brand]);
  client.setQueryData(["accounts"], [account]);
  client.setQueryData(["approvals"], [approval]);
  const data = { assets: [], jobs: [], projects: [], health: null };
  return renderToStaticMarkup(
    <QueryClientProvider client={client}>
      <StaticRouter location="/">
        <Routes>
          <Route element={<Outlet context={data} />}>
            <Route index element={element} />
          </Route>
        </Routes>
      </StaticRouter>
    </QueryClientProvider>,
  );
}

describe("release controls", () => {
  it("groups approvals by day and surfaces what blocks them", () => {
    const ui = page(<ApprovalsPage />);
    expect(ui).toContain("Game winner");
    expect(ui).toContain("Needs attention");
    expect(ui).toContain("open claim by League");
    expect(ui).toContain("@hoops · tiktok");
    expect(ui).toContain("Revoke");
  });
  it("lists brands and routes accounts to them", () => {
    const ui = page(<BrandsPage />);
    expect(ui).toContain("Hoops");
    expect(ui).toContain("background:#FFCC00");
    expect(ui).toMatch(/<option value="b" selected="">Hoops<\/option>/);
  });
});
