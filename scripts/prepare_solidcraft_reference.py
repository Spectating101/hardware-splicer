"""Prepare an explicit scene revision with the pinned, separately installed CLI.

The operator must verify upstream archive checksums and install the unmodified
web build under ROOT/web before running this local-only tool.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
import tempfile

# Running this script directly puts scripts/ ahead of PYTHONPATH, where the
# legacy hardware_splicer.py launcher shadows the installed package.
if __name__ == "__main__" and sys.path and Path(sys.path[0]).resolve() == Path(__file__).resolve().parent:
    sys.path.pop(0)

from hardware_splicer.project_scene_api import _scene_asset_path
from hardware_splicer.solidcraft_workspace import VERSION, MAX_DOCUMENT, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("cli", type=Path)
    parser.add_argument("scene")
    parser.add_argument("revision")
    args = parser.parse_args()
    cli = args.cli.resolve(strict=True)
    if subprocess.check_output([str(cli), "--version"], text=True, timeout=15).strip() != f"solidcraft-cli {VERSION}":
        parser.error("Expected pinned SolidCraft CLI " + VERSION)
    step = _scene_asset_path(args.scene, args.revision, "step")
    parts = _scene_asset_path(args.scene, args.revision, "parts")
    root = args.root.resolve()
    dest = root / "scenes" / args.scene / args.revision
    if not dest.resolve().is_relative_to(root / "scenes"):
        parser.error("Unsafe destination")
    if not (root / "web/index.html").is_file():
        parser.error("Install verified upstream web assets at ROOT/web first")
    dest.mkdir(parents=True, exist_ok=True)
    source_hashes = (digest(step), digest(parts))
    with tempfile.TemporaryDirectory(dir=dest) as temp:
        doc = Path(temp) / "design.json"
        subprocess.run([str(cli), "run", "--in", str(step), "--save", str(doc), "--quiet"],
                       check=True, timeout=120)
        if doc.stat().st_size > MAX_DOCUMENT or not isinstance(json.loads(doc.read_text()), dict):
            parser.error("Prepared document is invalid or exceeds limit")
        if source_hashes != (digest(step), digest(parts)):
            parser.error("Source changed during conversion")
        receipt = {"version": VERSION, "scene_id": args.scene, "revision": args.revision,
                   "step_sha256": source_hashes[0], "parts_sha256": source_hashes[1],
                   "document_sha256": digest(doc)}
        tmp_receipt = Path(temp) / "receipt.json"
        tmp_receipt.write_text(json.dumps(receipt, indent=2) + "\n")
        doc.replace(dest / "design.json")
        tmp_receipt.replace(dest / "receipt.json")
    print(dest)


if __name__ == "__main__":
    main()
