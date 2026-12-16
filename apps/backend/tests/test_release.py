"""Approvals must bind to one export and destination, recheck rights and refuse duplicates."""

import hashlib

from conftest import VIDEO, upload_ready
from fastapi.testclient import TestClient

from studio import worker


def render(client: TestClient, url: str, version: int) -> str:
    job = client.post(url + "/render", json={"version": version}).json()
    worker.execute(job["id"])
    return job["id"]


def test_approval_lifecycle(client: TestClient) -> None:
    clip = upload_ready(client, "Game.mp4", VIDEO)
    brand = client.post(
        "/api/brands", json={"name": "Hoops", "watermark": "@hoops", "caption_color": "FFCC00"}
    ).json()
    assert client.post("/api/brands", json={"name": "Hoops"}).status_code == 409
    mine = client.post(
        "/api/accounts", json={"platform": "tiktok", "handle": "@hoops", "brand_id": brand["id"]}
    ).json()
    other = client.post("/api/accounts", json={"platform": "youtube", "handle": "@other"}).json()
    assert (
        client.post("/api/accounts", json={"platform": "myspace", "handle": "x"}).status_code == 422
    )

    style = {k: brand[k] for k in ("id", "name", "watermark", "caption_color")}
    timeline = {
        "clips": [{"asset_id": clip, "start": 0, "end": 1}],
        "brand": style,
        "captions": [{"start": 0, "end": 1, "text": "Buckets"}],
    }
    project = client.post("/api/projects", json={"name": "Clip", "timeline": timeline}).json()
    url = "/api/projects/" + project["id"]
    job = render(client, url, 1)
    export = client.get(f"/api/jobs/{job}/file").content

    # Routing puts the brand's account first. Neither may be approved without recorded rights.
    routes = client.get(f"/api/jobs/{job}/destinations").json()
    assert [(d["account"]["id"], d["routed"]) for d in routes] == [
        (mine["id"], True),
        (other["id"], False),
    ]
    assert all("record its rights" in d["problems"][0] for d in routes)
    request = {"job_id": job, "account_id": mine["id"], "title": "Buckets"}
    assert client.post("/api/approvals", json=request).status_code == 422  # no confirmation
    request["confirm"] = True
    denied = client.post("/api/approvals", json=request)
    assert denied.status_code == 409 and "record its rights" in denied.json()["detail"]

    rights = {"basis": "owned", "holder": "Me", "platforms": ["tiktok"]}
    assert client.put(f"/api/assets/{clip}/rights", json=rights).status_code == 200
    assert client.get("/api/assets").json()[0]["rights"]["platforms"] == ["tiktok"]
    approved = client.post("/api/approvals", json=request)
    assert approved.status_code == 201, approved.json()
    approval = approved.json()
    assert approval["valid"] and approval["export_sha256"] == hashlib.sha256(export).hexdigest()

    # One live approval per export and account; other platforms still need a licence.
    assert client.post("/api/approvals", json=request).status_code == 409
    elsewhere = client.post("/api/approvals", json={**request, "account_id": other["id"]})
    assert elsewhere.status_code == 409 and "not licensed for youtube" in elsewhere.text

    # A claim invalidates the approval until it is released.
    claim = client.post("/api/claims", json={"asset_id": clip, "claimant": "League"}).json()
    (live,) = client.get("/api/approvals").json()
    assert not live["valid"] and "open claim by League" in live["problems"][0]
    client.put(f"/api/claims/{claim['id']}", json={"status": "released"})
    assert client.get("/api/approvals").json()[0]["valid"]

    # Expired rights and a newer project version both make the approval stale.
    client.put(f"/api/assets/{clip}/rights", json={**rights, "expires": "2020-01-01"})
    assert "expired" in client.get("/api/approvals").json()[0]["problems"][0]
    client.put(f"/api/assets/{clip}/rights", json=rights)
    client.put(url, json={"name": "Clip", "timeline": timeline, "version": 1})
    (stale,) = client.get("/api/approvals").json()
    assert not stale["valid"] and "newer version" in stale["problems"][0]
    assert (
        client.post("/api/approvals", json={**request, "account_id": other["id"]}).status_code
        == 409
    )

    # Revoking frees the slot; there is still no way to publish.
    revoked = client.post(f"/api/approvals/{approval['id']}/revoke").json()
    assert revoked["status"] == "revoked" and not revoked["valid"]
    assert client.post("/api/publish", json={"approval": approval["id"]}).status_code == 404
    new_job = render(client, url, 2)
    assert client.post("/api/approvals", json={**request, "job_id": new_job}).status_code == 201


def test_only_finished_renders_can_be_approved(client: TestClient) -> None:
    clip = upload_ready(client, "Game.mp4", VIDEO)
    account = client.post("/api/accounts", json={"platform": "tiktok", "handle": "me"}).json()
    timeline = {"clips": [{"asset_id": clip, "start": 0, "end": 1}]}
    project = client.post("/api/projects", json={"name": "Clip", "timeline": timeline}).json()
    queued = client.post(f"/api/projects/{project['id']}/render", json={"version": 1}).json()
    request = {"job_id": queued["id"], "account_id": account["id"], "title": "x", "confirm": True}
    assert client.post("/api/approvals", json=request).status_code == 409
    import_job = client.get("/api/jobs").json()[-1]["id"]
    assert client.post("/api/approvals", json={**request, "job_id": import_job}).status_code == 409
