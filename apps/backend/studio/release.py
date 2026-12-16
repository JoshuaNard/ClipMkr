"""Brands, destinations, rights, claims and approvals. Nothing here uploads anything.

An approval is the operator's sign-off for one export file, one account and fixed metadata.
Only this HTTP API creates approvals, and every read rechecks them against current rights,
claims and project versions. No worker or model can approve or publish.
"""

from datetime import date
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import planner
from .db import Account, Approval, Asset, Brand, Claim, Job, Project, Version, get_session, now
from .schemas import (
    AccountInput,
    AccountView,
    ApprovalInput,
    ApprovalView,
    BrandInput,
    BrandView,
    ClaimInput,
    ClaimUpdate,
    ClaimView,
    Destination,
    Rights,
    Timeline,
)

router = APIRouter(prefix="/api")
Db = Annotated[Session, Depends(get_session)]


def effective_rights(asset: Asset) -> Rights | None:
    """Recorded rights win. Permitted downloads fall back to their source licence."""
    if asset.rights:
        return Rights.model_validate(asset.rights)
    if asset.provenance and planner.permitted(asset):
        return Rights(basis=asset.provenance["permission"], holder=asset.provenance["creator"])
    return None


def problems(db: Session, timeline: Timeline, account: Account, today: date) -> list[str]:
    ids = [clip.asset_id for clip in timeline.clips]
    if timeline.soundtrack_id:
        ids.append(timeline.soundtrack_id)
    assets = {a.id: a for a in db.scalars(select(Asset).where(Asset.id.in_(ids)))}
    found = []
    for asset in assets.values():
        rights = effective_rights(asset)
        if asset.provenance and not planner.permitted(asset):
            found.append(f"{asset.name}: the source no longer permits use.")
        elif rights is None:
            found.append(f"{asset.name}: record its rights before approving.")
        elif rights.expires and rights.expires < today:
            found.append(f"{asset.name}: rights expired on {rights.expires}.")
        elif rights.platforms and account.platform not in rights.platforms:
            found.append(f"{asset.name}: not licensed for {account.platform}.")
        elif rights.accounts and account.id not in rights.accounts:
            found.append(f"{asset.name}: not licensed for {account.handle}.")
    claims = db.scalars(
        select(Claim).where(
            Claim.asset_id.in_(ids),
            Claim.status != "released",
            or_(Claim.account_id.is_(None), Claim.account_id == account.id),
        )
    )
    for claim in claims:
        found.append(f"{assets[claim.asset_id].name}: {claim.status} claim by {claim.claimant}.")
    return found


def rendered(db: Session, job_id: UUID) -> tuple[Job, Timeline]:
    job = db.get(Job, job_id)
    if not job or job.kind != "render" or job.status != "succeeded" or not job.output_sha256:
        raise HTTPException(409, "Approve a finished render.")
    version = db.scalars(
        select(Version).where(Version.project_id == job.project_id, Version.version == job.version)
    ).one()
    return job, Timeline.model_validate(version.timeline)


def review(db: Session, approval: Approval) -> ApprovalView:
    view = ApprovalView.model_validate(approval)
    if approval.status != "approved":
        return view
    job, timeline = rendered(db, approval.job_id)
    found = problems(db, timeline, db.get_one(Account, approval.account_id), now().date())
    if db.get_one(Project, job.project_id).version != job.version:
        found.append("The project has a newer version. Render and approve it again.")
    return view.model_copy(update={"problems": found, "valid": not found})


@router.get("/brands")
def brands(db: Db) -> list[BrandView]:
    return [BrandView.model_validate(b) for b in db.scalars(select(Brand).order_by(Brand.name))]


@router.post("/brands", status_code=201)
def create_brand(data: BrandInput, db: Db) -> BrandView:
    brand = Brand(**data.model_dump())
    db.add(brand)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "A brand with that name exists.") from exc
    return BrandView.model_validate(brand)


@router.put("/brands/{key}")
def update_brand(key: UUID, data: BrandInput, db: Db) -> BrandView:
    brand = db.get(Brand, key) or _missing("brand")
    for field, value in data.model_dump().items():
        setattr(brand, field, value)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "A brand with that name exists.") from exc
    return BrandView.model_validate(brand)


@router.delete("/brands/{key}", status_code=204)
def delete_brand(key: UUID, db: Db) -> None:
    db.execute(update(Account).where(Account.brand_id == key).values(brand_id=None))
    db.delete(db.get(Brand, key) or _missing("brand"))
    db.commit()


@router.get("/accounts")
def accounts(db: Db) -> list[AccountView]:
    rows = db.scalars(select(Account).order_by(Account.platform, Account.handle))
    return [AccountView.model_validate(a) for a in rows]


@router.post("/accounts", status_code=201)
def create_account(data: AccountInput, db: Db) -> AccountView:
    if data.brand_id and not db.get(Brand, data.brand_id):
        _missing("brand")
    account = Account(**data.model_dump())
    db.add(account)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "That account is already listed.") from exc
    return AccountView.model_validate(account)


@router.put("/accounts/{key}")
def route_account(key: UUID, data: AccountInput, db: Db) -> AccountView:
    account = db.get(Account, key) or _missing("account")
    if data.brand_id and not db.get(Brand, data.brand_id):
        _missing("brand")
    if (data.platform, data.handle) != (account.platform, account.handle):
        raise HTTPException(422, "Add a new account to change its platform or handle.")
    account.brand_id = data.brand_id
    db.commit()
    return AccountView.model_validate(account)


@router.put("/assets/{key}/rights")
def record_rights(key: UUID, data: Rights, db: Db) -> Rights:
    asset = db.get(Asset, key) or _missing("asset")
    asset.rights = data.model_dump(mode="json")
    db.commit()
    return data


@router.get("/claims")
def claims(db: Db) -> list[ClaimView]:
    rows = db.scalars(select(Claim).order_by(Claim.created_at.desc()))
    return [ClaimView.model_validate(c) for c in rows]


@router.post("/claims", status_code=201)
def create_claim(data: ClaimInput, db: Db) -> ClaimView:
    if not db.get(Asset, data.asset_id) or (
        data.account_id and not db.get(Account, data.account_id)
    ):
        _missing("asset or account")
    claim = Claim(**data.model_dump())
    db.add(claim)
    db.commit()
    return ClaimView.model_validate(claim)


@router.put("/claims/{key}")
def update_claim(key: UUID, data: ClaimUpdate, db: Db) -> ClaimView:
    claim = db.get(Claim, key) or _missing("claim")
    claim.status = data.status
    db.commit()
    return ClaimView.model_validate(claim)


@router.get("/jobs/{key}/destinations")
def destinations(key: UUID, db: Db) -> list[Destination]:
    """Every account, routed ones first, with what currently blocks approval."""
    _, timeline = rendered(db, key)
    brand = timeline.brand.id if timeline.brand else None
    result = [
        Destination(
            account=AccountView.model_validate(account),
            routed=brand is not None and account.brand_id == brand,
            problems=problems(db, timeline, account, now().date()),
        )
        for account in db.scalars(select(Account).order_by(Account.platform, Account.handle))
    ]
    return sorted(result, key=lambda d: not d.routed)


@router.get("/approvals")
def approvals(db: Db) -> list[ApprovalView]:
    rows = db.scalars(
        select(Approval).order_by(Approval.scheduled_at.is_(None), Approval.scheduled_at)
    )
    return [review(db, a) for a in rows]


@router.post("/approvals", status_code=201)
def approve(data: ApprovalInput, db: Db) -> ApprovalView:
    job, timeline = rendered(db, data.job_id)
    account = db.get(Account, data.account_id) or _missing("account")
    if db.get_one(Project, job.project_id).version != job.version:
        raise HTTPException(409, "Render the latest version before approving it.")
    if found := problems(db, timeline, account, now().date()):
        raise HTTPException(409, " ".join(found))
    fields: dict[str, Any] = data.model_dump(exclude={"confirm"})
    approval = Approval(**fields, export_sha256=job.output_sha256)
    db.add(approval)
    try:
        db.commit()
    except IntegrityError as exc:
        raise HTTPException(409, "This export is already approved for that account.") from exc
    return review(db, approval)


@router.post("/approvals/{key}/revoke")
def revoke(key: UUID, db: Db) -> ApprovalView:
    approval = db.get(Approval, key) or _missing("approval")
    approval.status = "revoked"
    db.commit()
    return review(db, approval)


def _missing(name: str) -> Any:
    raise HTTPException(404, f"That {name} does not exist.")
