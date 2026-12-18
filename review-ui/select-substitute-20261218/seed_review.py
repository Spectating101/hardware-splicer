import os
from pathlib import Path
from hardware_splicer.product_api import create_product_app
from hardware_splicer.project_store import ProjectStore
from hardware_splicer.part_substitution import SubstitutionSpecification
from hardware_splicer.project_part_substitutions import _assembly
import uvicorn
store=ProjectStore(Path(os.environ["D"])/"review-projects")
pid="ender3-penplotter-digital"
parts=[{"part_id":"fixture-rail","name":"Unlinked rail (declared fixture)"},
       {"part_id":"fixture-clamp","name":"Pen clamp (declared fixture)","geometry_ref":pid+":v1:part:pen-clamp"}]
spec=SubstitutionSpecification.model_validate({"parts":parts,"connections":[],"replace_part_id":"fixture-clamp","candidate":{"part_id":"proposed-clamp","name":"Proposed clamp"}})
if not (store.root/pid).exists():
    store.save(pid,{"projectId":pid,"projectName":"Plotter · substitution review fixture","mode":"greenfield","goal":"Inspect a declared clamp replacement. Repository reference geometry; no physical fit claim.","currentStage":"bench","intakeComplete":True,"partAssembly":_assembly(spec),"powerOnAuthorized":False},expected_revision=0)
uvicorn.run(create_product_app(store,ui_dist=Path("apps/splice-ui/dist").resolve()),host="127.0.0.1",port=int(os.environ["PORT"]))
