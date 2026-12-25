"""Drawing kit for a device inside and out: named bodies in CadQuery, each with its source, real materials, drawn surfaces; one GLB small enough for the browser, one STEP.
Millimetres, z up; the GLB is in metres, y up. Needs only what cad-python has. How to use it: ../device-inside-model.md. The pieces made of it: parts.py, the surfaces: art.py."""
import hashlib, io, json, math, struct
import numpy as np
import cadquery as cq
from cadquery import Workplane as W, Vector as V, Solid, Plane, Compound
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.BRepLib import BRepLib_ToolTriangulatedShape
from OCP.TopLoc import TopLoc_Location
from OCP.TopAbs import TopAbs_REVERSED

# colour, metal, rough, more
MAT = {
 "anodised": ("#3a3f47", 1.0, .34, {}), "glass_front": ("#050608", 0, .12, {"clearcoat": .45}), "glass_back": ("#20242b", 0, .10, {"clearcoat": 1}), "film": ("#1b1d21", 0, .62, {}),
 "clear": ("#ffffff", 0, .02, {"transmission": 1, "ior": 1.5, "thickness": .6}), "lens": ("#0a0d18", 0, .03, {"clearcoat": 1}),
 "magnesium": ("#b9b9b2", .75, .48, {}), "steel": ("#c2c4c6", 1, .28, {}), "nickel": ("#b7b09c", 1, .30, {}), "tin": ("#8f9193", .9, .42, {}), "gold": ("#e0ad4a", 1, .24, {}), "brass": ("#d0a24a", 1, .30, {}), "copper": ("#d98a63", 1, .32, {}),
 "copper_foil": ("#e2a088", .9, .38, {}), "black": ("#141518", 0, .52, {}), "black_soft": ("#0f1012", 0, .72, {}), "white": ("#ecebe6", 0, .5, {}), "red": ("#c3171d", 0, .6, {}), "chip": ("#17181a", 0, .56, {}), "silicon": ("#2c3036", .3, .22, {}),
 "solder_mask": ("#121722", .1, .34, {"clearcoat": .5}), "mask_edge": ("#8a7a4a", 0, .7, {}), "flex": ("#c0651c", .1, .34, {"clearcoat": .45}), "flex_black": ("#1c1d20", 0, .38, {"clearcoat": .3}), "graphite": ("#1a1b1e", .35, .46, {}),
 "cell": ("#23252a", .35, .40, {}), "ceramic_tan": ("#a5865f", 0, .5, {}), "ceramic_grey": ("#6d6a66", 0, .5, {}), "resistor": ("#0d0d0f", 0, .3, {}), "wire_white": ("#e9e9e4", 0, .38, {}), "wire_black": ("#16171a", 0, .42, {}), "rubber": ("#1a1b1d", 0, .85, {}),
 "epoxy": ("#17181b", 0, .30, {}), "fr4": ("#c9b26a", 0, .55, {}), "glue": ("#2a2b2e", 0, .8, {}), "led": ("#f2e27a", 0, .4, {}), "opal": ("#f4f3ee", 0, .35, {}),
 "terminal_blue": ("#1f5fae", 0, .42, {}), "terminal_green": ("#1f8a4c", 0, .42, {}), "relay_blue": ("#1c56b8", 0, .34, {"clearcoat": .3}), "can_black": ("#1b1c20", 0, .36, {"clearcoat": .3}), "wire_red": ("#c3201f", 0, .4, {}), "heat_shrink": ("#121315", 0, .6, {}), "aluminium": ("#b9bcc0", 1, .38, {}), "anodised_gold": ("#c08a22", 1, .36, {}), "abs_cream": ("#dedcd2", 0, .52, {}), "bakelite": ("#17181a", 0, .3, {"clearcoat": .4}), "button_red": ("#b81414", 0, .3, {"clearcoat": .6}), "button_green": ("#1c8a3c", 0, .3, {"clearcoat": .6}), "yellow": ("#e2b316", 0, .4, {}),
 "wire_orange": ("#dd6f14", 0, .42, {}), "wire_brown": ("#6a3f1f", 0, .45, {}), "wire_blue": ("#1f55b8", 0, .42, {}), "wire_green": ("#1f8a45", 0, .42, {}), "switch_blue": ("#1d6fc4", 0, .4, {}), "copper_bare": ("#c77a4a", 1, .35, {}), "resistor_blue": ("#5fa3c4", 0, .4, {"clearcoat": .3}), "glass_diode": ("#b5562a", 0, .12, {"clearcoat": 1}), "tan_disc": ("#c48a3a", 0, .45, {}),
}
UNITS = {}      # name -> {"says", "source", "layer", "module", "cover", "parts": [(shape, mat, tex)]}

def unit(name, says="", source="", layer=0, module=None, cover=False, runs=None, **more):
    """runs: [{"is": what runs there, "at": points, "tag": where along it the figure stands}]: where a cable really lies"""
    if name not in UNITS: UNITS[name] = dict(says=says, source=source, layer=layer, module=module, cover=cover, parts=[], runs=runs or [], more=more)
    return UNITS[name]
def solid(s):
    if isinstance(s, W): return s.vals()
    if isinstance(s, (list, tuple)): return [q for x in s for q in solid(x)]
    return [s]
def put(name, shape, mat, tex=None):
    """tex: (picture name, x0, y0, x1, y1): laid on the faces that look up, from that rectangle of the plane. (name, "down", (a, b, c), (d, e, f)): on the faces that look down, u = ax+by+c, v = dx+ey+f"""
    UNITS[name]["parts"].append((solid(shape), mat, tex))

def soft(p, sel, r):
    """edges rounded as far as the shape lets them"""
    for k in (1, .6, .3):
        try:
            q = p.faces(sel).edges().fillet(r*k) if sel != "|Z" else p.edges("|Z").fillet(r*k)
            if q.val().isValid() and q.val().Volume() > 0: return q
        except Exception: pass
    print("  not rounded:", [round(v, 1) for v in p.val().Center().toTuple()], sel, r); return p
def box(x0, y0, z0, x1, y1, z1, r=0, top=0, e="|Z"):
    b = W("XY").box(x1-x0, y1-y0, z1-z0, centered=False).translate((x0, y0, z0))
    if r: b = b.edges(e).fillet(min(r, (x1-x0)/2-.01, (y1-y0)/2-.01))
    return soft(b, ">Z", top) if top else b
def cyl(d, h, x, y, z, top=0):
    c = W(obj=Solid.makeCylinder(d/2, h, V(x, y, z)))
    return c.faces(">Z").edges().fillet(top) if top else c
def poly(pts, z0, z1, r=0, top=0):
    p = W("XY", origin=(0, 0, z0)).polyline(pts).close().extrude(z1-z0)
    if r: p = soft(p, "|Z", r)
    return soft(p, ">Z", top) if top else p
def band(pts, w, z0, z1, r=.8):
    """a flat cable of width w along a line of points; ``r``: its corners go round"""
    q = [np.array(p, float) for p in pts]; line = [q[0]]
    for a, b, c in zip(q, q[1:], q[2:]):
        k = min(w*.9*r, np.linalg.norm(b-a)*.48, np.linalg.norm(c-b)*.48)
        if k < .02 or abs(np.cross(np.append(b-a, 0), np.append(c-b, 0))[2]) < 1e-6: line.append(b); continue
        u, v = b+(a-b)/np.linalg.norm(a-b)*k, b+(c-b)/np.linalg.norm(c-b)*k; line += [(1-t)**2*u+2*t*(1-t)*b+t*t*v for t in np.linspace(0, 1, 7)]
    line = np.array(line+[q[-1]]); d = np.diff(line, axis=0); d /= np.linalg.norm(d, axis=1)[:, None]; n = np.stack([-d[:, 1], d[:, 0]], 1)
    m = np.vstack([n[:1], n[:-1]+n[1:], n[-1:]]); m[1:-1] /= (m[1:-1]*n[1:]).sum(1)[:, None]          # the corner of two lengths is cut on its half
    return W("XY", origin=(0, 0, z0)).polyline([tuple(p) for p in np.vstack([line+m*w/2, (line-m*w/2)[::-1]])]).close().extrude(z1-z0)
class cable:
    """a round cable along a smooth line through the points: a light tube on the screen, a solid in the STEP"""
    def __init__(s, pts, d): s.pts, s.d = [tuple(map(float, p)) for p in pts], d
    def mesh(s):
        from scipy.interpolate import CubicSpline
        q = np.array(s.pts); at = np.concatenate([[0], np.cumsum(np.maximum(np.linalg.norm(np.diff(q, axis=0), axis=1), 1e-6)**.5)]); f = CubicSpline(at, q); fine = f(np.linspace(0, at[-1], 400)); u = np.diff(fine, axis=0); u /= np.maximum(np.linalg.norm(u, axis=1), 1e-9)[:, None]
        keep, was = [0], u[0]                       # a new ring where it has turned by 9 degrees
        for i in range(1, 399):
            if u[i] @ was < .9877: keep.append(i); was = u[i]
        c = fine[keep+[399]]; t = u[keep+[398]]; k = 8 if s.d < 1.5 else 12; a = np.linspace(0, 2*math.pi, k, endpoint=False); n = np.cross(t[0], (0, 0, 1) if abs(t[0][2]) < .9 else (1, 0, 0)); P, N = [], []
        for o, w in zip(c, t): n = n-w*(n @ w); n /= np.linalg.norm(n); b = np.cross(w, n); ring = np.cos(a)[:, None]*n+np.sin(a)[:, None]*b; N.append(ring); P.append(o+ring*s.d/2)
        P, N = np.concatenate(P), np.concatenate(N); i = np.arange(len(c)-1)[:, None]*k+np.arange(k); j = np.arange(len(c)-1)[:, None]*k+(np.arange(k)+1) % k; out = [(P, N, np.concatenate([np.stack([i, j, i+k], -1).reshape(-1, 3), np.stack([j, j+k, i+k], -1).reshape(-1, 3)]), 0)]
        for o, w, ring, g in ((c[0], -t[0], P[:k], -1), (c[-1], t[-1], P[-k:], 1)): fan = np.array([(k, m, (m+1) % k)[::g] for m in range(k)]); out.append((np.vstack([ring, o]), np.tile(w, (k+1, 1)), fan, 0))
        return out
    def solid(s): return [q.val() for q in sweep(s.pts, s.d)]
def sweep(pts, d):
    """the cable as a solid: a sweep, else short straight pieces with a ball at each joint"""
    e = cq.Edge.makeSpline([V(*p) for p in pts])
    try:
        q = Solid.sweep(cq.Wire.makeCircle(d/2, e.startPoint(), e.tangentAt(0)), [], cq.Wire.assembleEdges([e]), makeSolid=True, isFrenet=False)
        if q.isValid() and q.Volume() > 0: return [W(obj=q)]
    except Exception: pass
    n = max(8, int(e.Length()/(2.5*d))); ps = e.positions([i/n for i in range(n+1)]); out = []
    for p, q in zip(ps, ps[1:]): out.append(Solid.makeCylinder(d/2, (q-p).Length, p, q-p))
    out += [Solid.makeSphere(d/2, V(0, 0, 0), V(0, 0, 1), -90, 90, 360).moved(cq.Location(p)) for p in ps[1:-1]]
    return [W(obj=x) for x in out]
def screw(x, y, z, d=2.5, h=.45):
    s = cyl(d, h, x, y, z, .14)
    return s.cut(box(x-.8, y-.17, z+h-.28, x+.8, y+.17, z+h+1)).cut(box(x-.17, y-.8, z+h-.28, x+.17, y+.8, z+h+1))

class Plan:
    """Shapes drawn from a plan. ``down``: y grows downwards, as places read off a photograph do."""
    def __init__(p, down=False): p.k = -1 if down else 1
    def box(p, x0, y0, z0, x1, y1, z1, r=0, top=0): a, b = sorted((p.k*y0, p.k*y1)); return box(x0, a, z0, x1, b, z1, r, top)
    def cyl(p, d, h, x, y, z, top=0): return cyl(d, h, x, p.k*y, z, top)
    def poly(p, pts, z0, z1, r=0, top=0): return poly([(x, p.k*y) for x, y in pts], z0, z1, r, top)
    def band(p, pts, w, z0, z1): return band([(x, p.k*y) for x, y in pts], w, z0, z1)
    def cable(p, pts, d): return cable([(x, p.k*y, z) for x, y, z in pts], d)
    def screw(p, x, y, z, d=2.5, h=.45): return screw(x, p.k*y, z, d, h)
    def lay(p, name, x0, y0, x1, y1): return (name, x0, p.k*y0, x1, p.k*y1) if p.k < 0 else (name, x0, y1, x1, y0)   # a picture's first row lies at y0 of a photograph, at y1 of a drawing
    def way(p, *pts): return [(x, p.k*y, z) for x, y, z in pts]

# ------------------------------------------------------------------ GLB
def lin(h):
    c = [int(h.lstrip("#")[i:i+2], 16)/255 for i in (0, 2, 4)]
    return [round(x/12.92 if x <= .04045 else ((x+.055)/1.055)**2.4, 5) for x in c]
def mesh(sh, tol, ang):
    """[(positions, normals, indices, whether it looks up)] for each face, with the surface's own normals"""
    if isinstance(sh, cable): return sh.mesh()
    BRepMesh_IncrementalMesh(sh.wrapped, tol, False, ang, True); out = []
    for f in sh.Faces():
        loc = TopLoc_Location(); t = BRep_Tool.Triangulation_s(f.wrapped, loc)
        if t is None: continue
        BRepLib_ToolTriangulatedShape.ComputeNormals_s(f.wrapped, t); tr = loc.Transformation(); rev = f.wrapped.Orientation() == TopAbs_REVERSED
        n = t.NbNodes(); P = np.empty((n, 3)); N = np.empty((n, 3))
        for i in range(1, n+1):
            p = t.Node(i).Transformed(tr); q = t.Normal(i).Transformed(tr); P[i-1] = p.X(), p.Y(), p.Z(); N[i-1] = q.X(), q.Y(), q.Z()
        I = np.array([t.Triangle(i).Get() for i in range(1, t.NbTriangles()+1)], int).reshape(-1, 3)-1
        if rev: I = I[:, ::-1]; N = -N
        out.append((P, N, I, 1 if (N[:, 2] > .98).all() else -1 if (N[:, 2] < -.98).all() else 0))
    return out
def export(path, groups, art, title="", tol=.03, ang=.32, extras=None, most=6.0):
    """groups: [(suffix, 4x4 place, units)]; art: {picture name: (PIL image, material it lies on, {"normal": PIL or None})}. A body that stands twice is stored once. ``most``: MB, over which it says so."""
    J = dict(asset=dict(version="2.0", generator="Hardware Splicer inside_model", extras=extras or {}), scene=0, scenes=[dict(nodes=[], name=title)], nodes=[], meshes=[], materials=[], accessors=[], bufferViews=[], textures=[], images=[], samplers=[dict(magFilter=9729, minFilter=9987, wrapS=33071, wrapT=33071)], extensionsUsed={"KHR_mesh_quantization"})
    B = bytearray(); mats, cache, stored = {}, {}, {}
    def view(data, target=None):
        while len(B) % 4: B.append(0)
        v = dict(buffer=0, byteOffset=len(B), byteLength=len(data)); B.extend(data)
        if target: v["target"] = target
        J["bufferViews"].append(v); return len(J["bufferViews"])-1
    def acc(a, kind, target, norm=False):
        a = np.ascontiguousarray(a); d = dict(componentType={"f4": 5126, "u4": 5125, "u2": 5123, "i2": 5122, "i1": 5120}[a.dtype.str[1:]], count=len(a), type=kind)
        key = (hashlib.sha1(a.tobytes()).digest(), d["componentType"], kind)
        if key in stored: return stored[key]
        if norm: d["normalized"] = True
        if kind == "VEC3" and a.dtype.str[1:] == "i2" and target == "place": d["min"], d["max"] = a.min(0).tolist(), a.max(0).tolist()
        wide = a.dtype.itemsize*(a.shape[1] if a.ndim > 1 else 1); full = wide+(-wide % 4) if a.ndim > 1 else wide
        if full != wide: a = np.hstack([a, np.zeros((len(a), (full-wide)//a.dtype.itemsize), a.dtype)])
        d["bufferView"] = view(a.tobytes(), 34962 if a.ndim > 1 else 34963)
        if a.ndim > 1: J["bufferViews"][d["bufferView"]]["byteStride"] = full
        J["accessors"].append(d); stored[key] = len(J["accessors"])-1; return stored[key]
    def picture(im, _=None):
        f = io.BytesIO(); im.save(f, "WEBP", quality=86, method=5); J["extensionsUsed"].add("EXT_texture_webp")
        J["images"].append(dict(bufferView=view(f.getvalue()), mimeType="image/webp")); J["textures"].append(dict(extensions={"EXT_texture_webp": {"source": len(J["images"])-1}}, sampler=0)); return len(J["textures"])-1
    def material(m, tex):
        key = (m, tex and tex[0])
        if key in mats: return mats[key]
        col, metal, rough, more = MAT[m]; ext = {}
        pbr = dict(baseColorFactor=[*lin(col), 1], metallicFactor=metal, roughnessFactor=rough); d = dict(name=f"hs-part {m}{' ' + tex[0] if tex else ''}", pbrMetallicRoughness=pbr)
        if tex:
            im, opt = art[tex[0]]; pbr["baseColorFactor"] = [1, 1, 1, 1]; pbr["baseColorTexture"] = dict(index=picture(im, im.mode != "RGBA"))
            if im.mode == "RGBA": d["alphaMode"] = "BLEND"
            if opt.get("mr"): pbr["metallicFactor"] = pbr["roughnessFactor"] = 1; pbr["metallicRoughnessTexture"] = dict(index=picture(opt["mr"], True))
            if opt.get("normal"): d["normalTexture"] = dict(index=picture(opt["normal"], True), scale=opt.get("bump", 1))
            if opt.get("glow"): d["emissiveTexture"] = dict(pbr["baseColorTexture"]); d["emissiveFactor"] = [opt["glow"]]*3; pbr["baseColorFactor"] = [.02, .02, .02, 1]
        if more.get("clearcoat"): ext["KHR_materials_clearcoat"] = dict(clearcoatFactor=more["clearcoat"], clearcoatRoughnessFactor=more.get("coat_rough", .06))
        if more.get("transmission"): ext["KHR_materials_transmission"] = dict(transmissionFactor=more["transmission"]); ext["KHR_materials_ior"] = dict(ior=more["ior"]); ext["KHR_materials_volume"] = dict(thicknessFactor=more["thickness"]/1000)
        if ext: d["extensions"] = ext; J["extensionsUsed"] |= set(ext)
        J["materials"].append(d); mats[key] = len(J["materials"])-1; return mats[key]
    R = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], float)   # z up to y up
    for suffix, place, units in groups:
        M = np.asarray(place, float); assert np.linalg.det(M[:3, :3]) > 0, "a place may turn a body, not mirror it"
        for name, u in units.items():
            by = {}
            for shapes, m, tex in u["parts"]:
                for s in shapes:
                    k = id(s)
                    if k not in cache: cache[k] = mesh(s, tol, ang)
                    for P, N, I, up in cache[k]:
                        by.setdefault((m, tex if tex and up == (-1 if tex[1] == "down" else 1) else None), []).append((P, N, I))
            prims = []; every = np.concatenate([f[0] for fs in by.values() for f in fs]) if by else None
            if every is None: continue
            mid = (every.min(0)+every.max(0))/2; half = float((every.max(0)-every.min(0)).max()/2) or 1    # each body in its own small box, whole numbers in it
            for (m, tex), fs in by.items():
                P = np.concatenate([f[0] for f in fs]); N = np.concatenate([f[1] for f in fs]); o = 0; I = []
                for f in fs: I.append(f[2]+o); o += len(f[0])
                I = np.concatenate(I).reshape(-1); uv = None
                if tex and tex[1] == "down": uv = np.stack([P[:, 0]*q[0]+P[:, 1]*q[1]+q[2] for q in tex[2:]], 1)
                elif tex: _, x0, y0, x1, y1 = tex; uv = np.stack([(P[:, 0]-x0)/(x1-x0), (P[:, 1]-y0)/(y1-y0)], 1)
                a = dict(POSITION=acc(np.round((P-mid)/half*32767).astype("<i2"), "VEC3", "place", True), NORMAL=acc(np.round(N/np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]*32767).astype("<i2"), "VEC3", None, True))
                if uv is not None: a["TEXCOORD_0"] = acc(np.round(uv*65535).astype("<u2"), "VEC2", None, True) if uv.min() >= 0 and uv.max() <= 1 else acc(uv.astype("<f4"), "VEC2", None)
                prims.append(dict(attributes=a, indices=acc(I.astype("<u2" if len(P) < 65535 else "<u4"), "SCALAR", None), material=material(m, tex)))
            turn = R @ M[:3, :3]; at = R @ (M[:3, :3] @ mid + M[:3, 3])/1000
            J["meshes"].append(dict(name=name+suffix, primitives=prims))
            far = lambda p: [round(float(c), 6) for c in (R @ (M[:3, :3] @ np.array(p, float)+M[:3, 3]))/1000]
            J["nodes"].append(dict(name=name+suffix, mesh=len(J["meshes"])-1, translation=at.tolist(), rotation=quat(turn), scale=[half/1000]*3, extras=dict(says=u["says"], source=u["source"], cover=u["cover"], **u["more"], **({"module": u["module"]} if u["module"] else {}),
                **({"layer": u["layer"], "axis": [round(float(c), 5) for c in R @ M[:3, 2]]} if u["layer"] is not None else {}), **({"runs": [dict(r, at=[far(p) for p in r["at"]]) for r in u["runs"]]} if u["runs"] else {}))))
            J["scenes"][0]["nodes"].append(len(J["nodes"])-1)
    J["extensionsUsed"] = sorted(J["extensionsUsed"]); J["extensionsRequired"] = [x for x in J["extensionsUsed"] if not x.startswith("KHR_materials")]; J["buffers"] = [dict(byteLength=len(B))]
    for k in ("textures", "images", "extensionsUsed"):
        if not J[k]: del J[k]
    j = json.dumps(J, separators=(",", ":"), ensure_ascii=False).encode(); j += b" "*(-len(j) % 4)
    while len(B) % 4: B.append(0)
    with open(path, "wb") as f: f.write(struct.pack("<4sII", b"glTF", 2, 28+len(j)+len(B))+struct.pack("<I4s", len(j), b"JSON")+j+struct.pack("<I4s", len(B), b"BIN\0")+bytes(B))
    if len(B) > most*1e6: print(f"  over {most} MB: fewer small parts, a larger tol, or smaller pictures")
    print(path, f"{(28+len(j)+len(B))/1e6:.1f} MB", len(J["nodes"]), "bodies", len(J["materials"]), "materials", sum(a["count"] for a in J["accessors"] if a["type"] == "SCALAR")//3, "triangles")
def quat(m):
    """a turn as x, y, z, w"""
    q = np.array([1+m[0, 0]-m[1, 1]-m[2, 2], 1-m[0, 0]+m[1, 1]-m[2, 2], 1-m[0, 0]-m[1, 1]+m[2, 2], 1+m.trace()]); i = int(q.argmax()); t = q[i]
    v = {0: (t, m[0, 1]+m[1, 0], m[2, 0]+m[0, 2], m[2, 1]-m[1, 2]), 1: (m[0, 1]+m[1, 0], t, m[1, 2]+m[2, 1], m[0, 2]-m[2, 0]), 2: (m[2, 0]+m[0, 2], m[1, 2]+m[2, 1], t, m[1, 0]-m[0, 1]), 3: (m[2, 1]-m[1, 2], m[0, 2]-m[2, 0], m[1, 0]-m[0, 1], t)}[i]
    v = np.array(v, float); return (v/np.linalg.norm(v)).tolist()
def step(path, groups, title="model"):
    a = cq.Assembly(name=title)
    for suffix, place, units in groups:
        M = np.asarray(place, float); L = cq.Location(cq.Plane((M[0, 3], M[1, 3], M[2, 3]), tuple(M[:3, 0]), tuple(M[:3, 2])))
        for name, u in units.items():
            by = {}
            for shapes, m, _ in u["parts"]: by.setdefault(m, []).extend(q for x in shapes for q in (x.solid() if isinstance(x, cable) else [x]))
            g = cq.Assembly(name=(name+suffix).replace("/", " "))
            for m, ss in by.items(): g.add(Compound.makeCompound(ss) if len(ss) > 1 else ss[0], name=m, color=cq.Color(MAT[m][0]))
            a.add(g, name=(name+suffix).replace("/", " "), loc=L)
    a.export(path)
