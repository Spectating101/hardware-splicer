"""Runs on a graphics card, not in HS: photo.jpg in, out/shape.glb and out/mask.png out. Every piece is MIT licensed and fixed to one version.

BiRefNet cuts the thing out of its ground; TripoSG makes a closed shape of it. TripoSG's own cutter is not used: its licence bars paid work.
"""
import json
import os
import subprocess
import sys

TRIPOSG, SHAPE, CUT = "a2fce33522cebc080247ad35ab811aeeedc19581", "2c1c516d22d58db486a058d98d31bb6177344e06", "ee8863f3d5a45cee9a24359528309b5b8b8ced06"
FACES = 120_000


def say(what: str) -> None:
    print(f"HS: {what}", flush=True)


say("gets its tools ready")
os.makedirs("out", exist_ok=True)
os.makedirs("/content/TripoSG", exist_ok=True)
for cmd in ("init -q", "remote add origin https://github.com/VAST-AI-Research/TripoSG.git", f"fetch -q --depth 1 origin {TRIPOSG}", "checkout -q FETCH_HEAD"):
    subprocess.run(f"git -C /content/TripoSG {cmd}", shell=True, check=True)
sys.path.insert(0, "/content/TripoSG")

import importlib  # noqa: E402

import numpy as np  # noqa: E402
import torch  # noqa: E402
import trimesh  # noqa: E402
from huggingface_hub import snapshot_download  # noqa: E402
from PIL import Image  # noqa: E402
from scipy import ndimage  # noqa: E402
from torchvision import transforms as T  # noqa: E402
from transformers import AutoModelForImageSegmentation  # noqa: E402

photo = Image.open("photo.jpg").convert("RGB")
say("cuts the thing out of the photograph")
cutter = AutoModelForImageSegmentation.from_pretrained("ZhengPeng7/BiRefNet", revision=CUT, trust_remote_code=True).to("cuda").eval().float()
x = T.Compose([T.Resize((1024, 1024)), T.ToTensor(), T.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])])(photo)[None].to("cuda")
with torch.no_grad():
    m = cutter(x)[-1].sigmoid()[0, 0].float().cpu().numpy()
m = np.array(Image.fromarray((m * 255).astype("uint8")).resize(photo.size)) / 255.0
label, count = ndimage.label(m > 0.5)
if not count:
    sys.exit("HS-NO: no single thing stands out in this photograph")
if count > 1:
    m = m * (label == 1 + int(np.argmax(ndimage.sum(m > 0.5, label, range(1, count + 1)))))
share = float((m > 0.5).mean())
if not 0.01 < share < 0.985:
    sys.exit("HS-NO: no single thing stands out in this photograph")
Image.fromarray((m * 255).astype("uint8")).save("out/mask.png")
a = np.array(photo) * m[..., None] + 255 * (1 - m[..., None])
ys, xs = np.where(m > 0.5)
a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
s = int(max(a.shape[:2]) * 1.12)
c = np.full((s, s, 3), 255.0)
y, x0 = (s - a.shape[0]) // 2, (s - a.shape[1]) // 2
c[y:y + a.shape[0], x0:x0 + a.shape[1]] = a
picture = Image.fromarray(c.astype("uint8")).resize((1024, 1024))
del cutter, x
torch.cuda.empty_cache()

import diffusers.models.normalization as norms  # noqa: E402

if not hasattr(norms, "LayerNorm"):  # newer diffusers dropped this alias
    norms.LayerNorm = torch.nn.LayerNorm
from triposg.pipelines.pipeline_triposg import TripoSGPipeline  # noqa: E402

for name in ("schedulers.scheduling_rectified_flow", "models.autoencoders.autoencoder_kl_triposg", "models.transformers.triposg_transformer", "models.autoencoders", "models.transformers", "schedulers"):
    importlib.import_module(f"triposg.{name}")
say("fetches the shape maker")
pipe = TripoSGPipeline.from_pretrained(snapshot_download("VAST-AI/TripoSG", revision=SHAPE)).to("cuda", torch.float16)
say("makes the shape")
got = pipe(image=picture, generator=torch.Generator(device="cuda").manual_seed(42), num_inference_steps=50, guidance_scale=7.0, use_flash_decoder=False).samples[0]
mesh = trimesh.Trimesh(got[0].astype(np.float32), np.ascontiguousarray(got[1]))
say("makes it smaller")
import pymeshlab  # noqa: E402

ms = pymeshlab.MeshSet()
ms.add_mesh(pymeshlab.Mesh(mesh.vertices, mesh.faces))
if len(mesh.faces) > FACES:
    ms.meshing_decimation_quadric_edge_collapse(targetfacenum=FACES)
out = ms.current_mesh()
trimesh.Trimesh(out.vertex_matrix(), out.face_matrix()).export("out/shape.glb")
json.dump({"share_of_photo": round(share, 3), "faces": int(out.face_number())}, open("out/made.json", "w"))
say("is done")
