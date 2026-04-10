"""
competitor-pulse: Competitor website change monitor.
Track competitor sites for content changes, pricing updates, new features,
and receive instant alerts via email or webhook.
"""

import os
import json
import hashlib
import difflib
import asyncio
from datetime import datetime, timedelta
from typing import List, Optional, Dict
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, HttpUrl
import uvicorn
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.triggers.cron import CronTrigger

from database import db, save_db, init_db
from notifier import send_change_alert, send_webhook

app = FastAPI(
    title="CompetitorPulse",
    description="Competitor website change monitor with instant alerts",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

scheduler = BackgroundScheduler()


# ─── Models ──────────────────────────────────────────────────────────────────

class MonitorTarget(BaseModel):
    target_id: str
    name: str
    url: str
    selector: Optional[str] = None      # CSS selector to watch (None = full page)
    check_interval_minutes: int = 60
    alert_email: Optional[str] = None
    webhook_url: Optional[str] = None
    ignore_patterns: Optional[List[str]] = []  # regex patterns to ignore in diffs
    tags: Optional[List[str]] = []       # e.g. ["pricing", "homepage", "features"]
    active: bool = True

class CompetitorGroup(BaseModel):
    group_id: str
    name: str
    description: Optional[str] = None
    target_ids: List[str] = []

class CheckRequest(BaseModel):
    target_id: str
    force: bool = False  # bypass interval check


# ─── Routes ──────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def startup():
    init_db()
    _schedule_all_targets()


@app.get("/", response_class=HTMLResponse)
async def root():
    with open("templates/index.html") as f:
        return HTMLResponse(content=f.read())


@app.post("/api/targets", status_code=201)
async def create_target(target: MonitorTarget):
    if any(t["target_id"] == target.target_id for t in db["targets"]):
        raise HTTPException(status_code=409, detail="Target already exists")
    db["targets"].append(target.dict())
    save_db()
    _schedule_target(target)
    return {"message": "Target added", "target_id": target.target_id}


@app.get("/api/targets")
async def list_targets():
    targets = []
    for t in db["targets"]:
        last_check = next(
            (c for c in reversed(db["checks"]) if c["target_id"] == t["target_id"]),
            None,
        )
        targets.append({
            **t,
            "last_checked": last_check["checked_at"] if last_check else None,
            "last_changed": _last_change_date(t["target_id"]),
            "change_count": len([c for c in db["changes"] if c["target_id"] == t["target_id"]]),
        })
    return {"targets": targets, "count": len(targets)}


@app.get("/api/targets/{target_id}")
async def get_target(target_id: str):
    t = next((t for t in db["targets"] if t["target_id"] == target_id), None)
    if not t:
        raise HTTPException(status_code=404, detail="Target not found")
    return t


@app.put("/api/targets/{target_id}")
async def update_target(target_id: str, updates: dict):
    idx = next((i for i, t in enumerate(db["targets"]) if t["target_id"] == target_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Target not found")
    db["targets"][idx] = {**db["targets"][idx], **updates, "target_id": target_id}
    save_db()
    return db["targets"][idx]


@app.delete("/api/targets/{target_id}")
async def delete_target(target_id: str):
    idx = next((i for i, t in enumerate(db["targets"]) if t["target_id"] == target_id), None)
    if idx is None:
        raise HTTPException(status_code=404, detail="Target not found")
    db["targets"].pop(idx)
    save_db()
    job_id = f"check_{target_id}"
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
    return {"message": "Target deleted"}


@app.post("/api/check")
async def trigger_check(req: CheckRequest, background_tasks: BackgroundTasks):
    t = next((t for t in db["targets"] if t["target_id"] == req.target_id), None)
    if not t:
        raise HTTPException(status_code=404, detail="Target not found")
    background_tasks.add_task(_check_target, t, req.force)
    return {"message": f"Check queued for {req.target_id}"}


@app.get("/api/changes/{target_id}")
async def get_changes(target_id: str, limit: int = 20):
    changes = [c for c in db["changes"] if c["target_id"] == target_id]
    changes = sorted(changes, key=lambda c: c["detected_at"], reverse=True)[:limit]
    return {"changes": changes, "count": len(changes)}


@app.get("/api/changes")
async def get_all_changes(limit: int = 50, days: int = 7):
    cutoff = (datetime.utcnow() - timedelta(days=days)).isoformat()
    changes = [c for c in db["changes"] if c["detected_at"] >= cutoff]
    changes = sorted(changes, key=lambda c: c["detected_at"], reverse=True)[:limit]
    return {"changes": changes, "count": len(changes)}


@app.get("/api/snapshots/{target_id}")
async def get_snapshots(target_id: str, limit: int = 10):
    snaps = [s for s in db["snapshots"] if s["target_id"] == target_id]
    snaps = sorted(snaps, key=lambda s: s["captured_at"], reverse=True)[:limit]
    return {"snapshots": snaps, "count": len(snaps)}


@app.post("/api/groups", status_code=201)
async def create_group(group: CompetitorGroup):
    db["groups"].append(group.dict())
    save_db()
    return {"message": "Group created", "group_id": group.group_id}


@app.get("/api/groups")
async def list_groups():
    return {"groups": db["groups"]}


@app.get("/api/dashboard")
async def dashboard():
    recent_cutoff = (datetime.utcnow() - timedelta(days=7)).isoformat()
    recent_changes = [c for c in db["changes"] if c["detected_at"] >= recent_cutoff]
    active_targets = [t for t in db["targets"] if t.get("active", True)]

    most_active = {}
    for c in recent_changes:
        most_active[c["target_id"]] = most_active.get(c["target_id"], 0) + 1

    return {
        "total_targets": len(active_targets),
        "changes_last_7d": len(recent_changes),
        "most_active_targets": sorted(most_active.items(), key=lambda x: -x[1])[:5],
        "recent_changes": recent_changes[:10],
    }


@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat()}


# ─── Core Scraping & Diff Logic ──────────────────────────────────────────────

async def _fetch_content(url: str, selector: Optional[str] = None) -> str:
    """Fetch page content, optionally scoped to a CSS selector."""
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (compatible; CompetitorPulse/1.0; "
            "+https://github.com/Everaldtah/competitor-pulse)"
        )
    }
    async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
        response = await client.get(url, headers=headers)
        response.raise_for_status()

    soup = BeautifulSoup(response.text, "html.parser")

    # Remove noise: scripts, styles, nav, footer
    for tag in soup(["script", "style", "nav", "footer", "iframe", "noscript"]):
        tag.decompose()

    if selector:
        elements = soup.select(selector)
        text = "\n".join(el.get_text(separator="\n", strip=True) for el in elements)
    else:
        text = soup.get_text(separator="\n", strip=True)

    # Normalize whitespace
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return "\n".join(lines)


async def _check_target(target: dict, force: bool = False):
    target_id = target["target_id"]
    now = datetime.utcnow().isoformat()

    if not force:
        # Check if it's time for another check
        last = next(
            (c for c in reversed(db["checks"]) if c["target_id"] == target_id),
            None,
        )
        if last:
            last_time = datetime.fromisoformat(last["checked_at"])
            interval = timedelta(minutes=target.get("check_interval_minutes", 60))
            if datetime.utcnow() - last_time < interval:
                return

    try:
        content = await _fetch_content(target["url"], target.get("selector"))
        content_hash = hashlib.sha256(content.encode()).hexdigest()

        check_record = {
            "target_id": target_id,
            "checked_at": now,
            "hash": content_hash,
            "success": True,
        }
        db["checks"].append(check_record)

        # Find previous snapshot
        prev_snaps = [s for s in db["snapshots"] if s["target_id"] == target_id]
        prev_snap = sorted(prev_snaps, key=lambda s: s["captured_at"])[-1] if prev_snaps else None

        # Store snapshot (keep last 10)
        snap = {
            "target_id": target_id,
            "captured_at": now,
            "hash": content_hash,
            "content": content[:50000],  # store up to 50KB
        }
        db["snapshots"].append(snap)
        # Trim to 10 most recent per target
        snaps = [s for s in db["snapshots"] if s["target_id"] == target_id]
        if len(snaps) > 10:
            oldest = sorted(snaps, key=lambda s: s["captured_at"])[:-10]
            for old in oldest:
                db["snapshots"].remove(old)

        if prev_snap and prev_snap["hash"] != content_hash:
            # Content changed — compute diff
            old_lines = prev_snap["content"].splitlines()
            new_lines = content[:50000].splitlines()
            diff = list(difflib.unified_diff(
                old_lines, new_lines,
                fromfile=f"{target['name']} (before)",
                tofile=f"{target['name']} (after)",
                lineterm="",
                n=3,
            ))
            diff_text = "\n".join(diff[:200])  # limit diff size

            change_record = {
                "change_id": f"chg_{int(datetime.utcnow().timestamp())}",
                "target_id": target_id,
                "target_name": target["name"],
                "url": target["url"],
                "detected_at": now,
                "old_hash": prev_snap["hash"],
                "new_hash": content_hash,
                "diff_preview": diff_text,
                "lines_added": sum(1 for l in diff if l.startswith("+")),
                "lines_removed": sum(1 for l in diff if l.startswith("-")),
            }
            db["changes"].append(change_record)
            save_db()

            print(f"[change] {target['name']} changed at {now}")
            await _send_alerts(target, change_record)
        else:
            save_db()
            print(f"[check] {target['name']} — no change ({now})")

    except Exception as e:
        db["checks"].append({
            "target_id": target_id,
            "checked_at": now,
            "success": False,
            "error": str(e),
        })
        save_db()
        print(f"[error] Failed to check {target['name']}: {e}")


async def _send_alerts(target: dict, change: dict):
    if target.get("alert_email"):
        await send_change_alert(
            to_email=target["alert_email"],
            target_name=target["name"],
            url=target["url"],
            change=change,
        )
    if target.get("webhook_url"):
        await send_webhook(target["webhook_url"], change)


# ─── Scheduler ───────────────────────────────────────────────────────────────

def _schedule_target(target: MonitorTarget):
    job_id = f"check_{target.target_id}"
    interval = max(5, target.check_interval_minutes)  # minimum 5 min
    if scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
    if target.active:
        scheduler.add_job(
            lambda: asyncio.run(_check_target(target.dict())),
            IntervalTrigger(minutes=interval),
            id=job_id,
        )


def _schedule_all_targets():
    for t in db["targets"]:
        if t.get("active", True):
            _schedule_target(MonitorTarget(**t))
    if not scheduler.running:
        scheduler.start()


def _last_change_date(target_id: str) -> Optional[str]:
    changes = [c for c in db["changes"] if c["target_id"] == target_id]
    if not changes:
        return None
    return sorted(changes, key=lambda c: c["detected_at"])[-1]["detected_at"]


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8002, reload=True)
