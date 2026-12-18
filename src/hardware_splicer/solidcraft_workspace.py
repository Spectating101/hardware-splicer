"""Opt-in, local SolidCraft reference documents; no design mutation endpoint."""
import hashlib
import json
import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles

VERSION = "0.67.1"
MAX_DOCUMENT = 12 * 1024 * 1024
ENV = "HARDWARE_SPLICER_SOLIDCRAFT_ROOT"


def workspace_root():
    configured = os.environ.get(ENV, "").strip()
    return Path(configured).resolve() if configured else None


def mount_editor(app):
    """Only mount an explicitly provisioned, trusted local upstream build."""
    root = workspace_root()
    if root is not None and (root / "web/index.html").is_file():
        app.mount("/solidcraft", StaticFiles(directory=root / "web", html=True), name="solidcraft")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def reference_document(scene_id, revision):
    # Reuse the existing manifest confinement checks, never accept arbitrary file paths.
    from .project_scene_api import _scene_asset_path

    root = workspace_root()
    if root is None or not (root / "web/index.html").is_file():
        raise HTTPException(404, "Optional SolidCraft editor not provisioned")
    step = _scene_asset_path(scene_id, revision, "step")
    parts = _scene_asset_path(scene_id, revision, "parts")
    target = root / "scenes" / scene_id / revision
    try:
        if not target.resolve().is_relative_to(root / "scenes"):
            raise ValueError("unconfined document")
        receipt_path = target / "receipt.json"
        document_path = target / "design.json"
        if any(p.is_symlink() or not p.resolve().is_relative_to(target.resolve())
               for p in (receipt_path, document_path)):
            raise ValueError("unconfined file")
        if receipt_path.stat().st_size > 65536 or document_path.stat().st_size > MAX_DOCUMENT:
            raise ValueError("oversized document")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        if receipt != {"version": VERSION, "scene_id": scene_id, "revision": revision,
                       "step_sha256": digest(step), "parts_sha256": digest(parts),
                       "document_sha256": digest(document_path)}:
            raise ValueError("source or document changed")
        text = document_path.read_text(encoding="utf-8")
        if not isinstance(json.loads(text), dict):
            raise ValueError("invalid document")
        sidecar = json.loads(parts.read_text(encoding="utf-8"))
        if not isinstance(sidecar.get("parts"), list):
            raise ValueError("invalid parts")
    except (OSError, ValueError, TypeError, AttributeError):
        raise HTTPException(404, "Prepared reference CAD unavailable or stale") from None
    return {"scene_id": scene_id, "revision": revision, "version": VERSION,
            "source_sha256": receipt["step_sha256"], "document": text,
            "parts": sidecar["parts"]}
