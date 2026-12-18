"""Serve the real checked-in archives and built UI with an isolated project store."""
import os
from pathlib import Path

import uvicorn
from hardware_splicer.product_api import create_product_app
from hardware_splicer.project_store import ProjectStore

out = Path(os.environ["REVIEW_OUT"])
uvicorn.run(create_product_app(ProjectStore(out / "projects"), ui_dist=Path("apps/splice-ui/dist").resolve()),
            host="127.0.0.1", port=int(os.environ.get("REVIEW_PORT", "8897")))
