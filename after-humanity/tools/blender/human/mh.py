"""MakeHuman (CC0 assets) data access — pure numpy, no bpy, no MakeHuman code.

Coordinate systems
    MH   : decimetres, Y up, character faces +Z, character's left = +X
    BVH  : decimetres, Z up, character faces -Y, left = +X  (face-poseunits.bvh)
    GAME : metres, Z up, character faces +Y, left = -X     (Blender build space, as Category 1 rigs)
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
MH_DIR = ROOT / "content" / "_cache" / "makehuman"

# MH (x, y, z) -> GAME (-x, z, y)  [proper rotation, det = +1]
MH_TO_GAME = np.array([[-1.0, 0, 0], [0, 0, 1.0], [0, 1.0, 0]])
# BVH (x, y, z) -> GAME (-x, -y, z)  [180 deg about Z]
BVH_TO_GAME = np.diag([-1.0, -1.0, 1.0])


class BaseMesh:
    def __init__(self, path: Path = MH_DIR / "base.obj"):
        V, VT, faces, fuv, groups = [], [], [], [], []
        g = None
        for line in open(path):
            if line.startswith("v "):
                V.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("vt "):
                VT.append([float(x) for x in line.split()[1:3]])
            elif line.startswith("g "):
                g = line.split()[1]
            elif line.startswith("f "):
                vi, ti = [], []
                for tok in line.split()[1:]:
                    p = tok.split("/")
                    vi.append(int(p[0]) - 1)
                    ti.append(int(p[1]) - 1 if len(p) > 1 and p[1] else -1)
                faces.append(vi)
                fuv.append(ti)
                groups.append(g)
        self.V0 = np.array(V)
        self.VT = np.array(VT)
        self.faces = faces
        self.fuv = fuv
        self.groups = groups
        self.V = self.V0.copy()

    def group_faces(self, name):
        return [i for i, g in enumerate(self.groups) if g == name]

    def group_verts(self, name):
        return sorted({v for i in self.group_faces(name) for v in self.faces[i]})


class Targets:
    def __init__(self, path: Path = MH_DIR / "targets.npz"):
        self.npz = np.load(path)
        self.names = {k[len("targets/"): -len(".index")] for k in self.npz.files if k.endswith(".index")}

    def get(self, name):
        key = name if name.startswith("targets/") else "targets/" + name
        idx = self.npz[key + ".index"].astype(np.int64)
        vec = self.npz[key + ".vector"].astype(np.float64) * 1e-3   # compiled int16 millidecimetres
        return idx, vec

    def apply(self, V, name, w):
        if abs(w) < 1e-6:
            return
        idx, vec = self.get(name)
        if len(idx):
            V[idx] += w * vec


def _interp3(v, names):
    """MakeHuman-style weights for a 0..1 slider over three anchors (min, average, max)."""
    lo, mid, hi = names
    if v < 0.5:
        return {lo: 1 - v / 0.5, mid: v / 0.5}
    return {mid: 1 - (v - 0.5) / 0.5, hi: (v - 0.5) / 0.5}


def macro_weights(gender=0.5, age=0.5, muscle=0.5, weight=0.5, height=0.5, proportions=0.5, race=None):
    """Return {target_name: weight} for the MH macro modifiers (adult ages only: age 0.5 = 25 y, 1.0 = 90 y)."""
    race = race or {"african": 1 / 3, "asian": 1 / 3, "caucasian": 1 / 3}
    g = {"female": 1 - gender, "male": gender}
    a = {"young": 1.0} if age <= 0.5 else {"young": 1 - (age - 0.5) / 0.5, "old": (age - 0.5) / 0.5}
    m = _interp3(muscle, ("minmuscle", "averagemuscle", "maxmuscle"))
    w = _interp3(weight, ("minweight", "averageweight", "maxweight"))
    out = {}

    def add(k, v):
        if v > 1e-6:
            out[k] = out.get(k, 0.0) + v
    for gk, gv in g.items():
        for ak, av in a.items():
            for rk, rv in race.items():
                add(f"macrodetails/{rk}-{gk}-{ak}", gv * av * rv)
            for mk, mv in m.items():
                for wk, wv in w.items():
                    add(f"macrodetails/universal-{gk}-{ak}-{mk}-{wk}", gv * av * mv * wv)
                    if height != 0.5:
                        hk = "maxheight" if height > 0.5 else "minheight"
                        add(f"macrodetails/height/{gk}-{ak}-{mk}-{wk}-{hk}", gv * av * mv * wv * abs(height - 0.5) * 2)
                    if proportions != 0.5:
                        pk = "idealproportions" if proportions > 0.5 else "uncommonproportions"
                        add(f"macrodetails/proportions/{gk}-{ak}-{mk}-{wk}-{pk}",
                            gv * av * mv * wv * abs(proportions - 0.5) * 2)
    return out


class Skeleton:
    def __init__(self, path: Path = MH_DIR / "default.mhskel", weights: Path = MH_DIR / "default_weights.mhw"):
        d = json.loads(Path(path).read_text())
        self.bones = d["bones"]
        self.joints = d["joints"]
        self.planes = d["planes"]
        self.weights = json.loads(Path(weights).read_text())["weights"]
        # topological order
        order, seen = [], set()

        def visit(b):
            if b in seen:
                return
            p = self.bones[b]["parent"]
            if p:
                visit(p)
            seen.add(b)
            order.append(b)
        for b in self.bones:
            visit(b)
        self.order = order

    def joint_pos(self, V, jname):
        return V[self.joints[jname]].mean(0)

    def bone_head_tail(self, V, bone):
        b = self.bones[bone]
        return self.joint_pos(V, b["head"]), self.joint_pos(V, b["tail"])

    def plane_normal(self, V, bone):
        """MakeHuman roll reference: normal of the bone's rotation plane (3 joints)."""
        names = self.planes.get(self.bones[bone]["rotation_plane"])
        if not names:
            return None
        p = [self.joint_pos(V, n) for n in names]
        n = np.cross(p[1] - p[0], p[2] - p[1])
        ln = np.linalg.norm(n)
        return n / ln if ln > 1e-9 else None


def fit_mhclo(path: Path, V_base: np.ndarray):
    """Fit an .mhclo proxy (e.g. high-poly eyes) to a (possibly morphed) base mesh. Returns proxy verts (MH space)."""
    lines = Path(path).read_text().splitlines()
    scales = {}
    refs = []
    in_verts = False
    obj_file = None
    for ln in lines:
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        tok = s.split()
        if tok[0] in ("x_scale", "y_scale", "z_scale"):
            scales[tok[0][0]] = (int(tok[1]), int(tok[2]), float(tok[3]))
        elif tok[0] == "obj_file":
            obj_file = tok[1]
        elif tok[0] == "verts":
            in_verts = True
            continue
        elif in_verts:
            if len(tok) == 9:
                refs.append(([int(t) for t in tok[:3]], [float(t) for t in tok[3:6]], [float(t) for t in tok[6:9]]))
            elif len(tok) == 1 and tok[0].isdigit():
                refs.append(([int(tok[0])] * 3, [1.0, 0, 0], [0.0, 0, 0]))
            else:
                in_verts = False
    sc = np.array([abs(V_base[scales[a][0], i] - V_base[scales[a][1], i]) / scales[a][2]
                   for i, a in enumerate("xyz")])
    out = np.zeros((len(refs), 3))
    for k, (idx, w, off) in enumerate(refs):
        out[k] = sum(w[j] * V_base[idx[j]] for j in range(3)) + np.array(off) * sc
    return out, obj_file


def load_obj_simple(path: Path):
    V, VT, F, FT = [], [], [], []
    for line in open(path):
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vt "):
            VT.append([float(x) for x in line.split()[1:3]])
        elif line.startswith("f "):
            vi, ti = [], []
            for tok in line.split()[1:]:
                p = tok.split("/")
                vi.append(int(p[0]) - 1)
                ti.append(int(p[1]) - 1 if len(p) > 1 and p[1] else -1)
            F.append(vi)
            FT.append(ti)
    return np.array(V), np.array(VT), F, FT


# ---------------------------------------------------------------- face pose units (BVH)
def _rot(axis, deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    if axis == "X":
        return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])
    if axis == "Y":
        return np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])


def load_poseunits(bvh: Path = MH_DIR / "face-poseunits.bvh", meta: Path = MH_DIR / "face-poseunits.json"):
    """Return {unit_name: {bone: R_local (3x3, GAME axes)}} — rotations relative to rest, BVH convention
    (joint frames world-aligned at rest), converted to GAME axes.  Only non-trivial rotations kept."""
    names = json.loads(Path(meta).read_text())["framemapping"]
    joints, chans, stack = [], [], []
    lines = Path(bvh).read_text().splitlines()
    i = 0
    while i < len(lines):
        t = lines[i].split()
        if not t:
            i += 1
            continue
        if t[0] in ("ROOT", "JOINT"):
            joints.append(t[1])
            stack.append(t[1])
        elif t[0] == "End":
            stack.append(None)
        elif t[0] == "}":
            stack.pop()
        elif t[0] == "CHANNELS":
            chans.append((joints[-1], t[2:]))
        elif t[0] == "MOTION":
            break
        i += 1
    nfr = int(lines[i + 1].split()[1])
    data = [list(map(float, lines[i + 3 + k].split())) for k in range(nfr)]
    units = {}
    for f, name in enumerate(names[:nfr]):
        row = data[f]
        c = 0
        bones = {}
        for jn, ch in chans:
            R = np.eye(3)
            for axis_name in ch:
                v = row[c]
                c += 1
                if axis_name.endswith("rotation"):
                    R = R @ _rot(axis_name[0], v)
            ang = math.degrees(math.acos(max(-1.0, min(1.0, (np.trace(R) - 1) / 2))))
            if ang > 0.05:
                bones[jn] = BVH_TO_GAME @ R @ BVH_TO_GAME.T
        units[name] = bones
    return units


def to_game(V):
    return (np.asarray(V) @ MH_TO_GAME.T) * 0.1
