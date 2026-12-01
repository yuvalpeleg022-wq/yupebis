"""Level loading: architecture, instanced props, static colliders, rooms and visibility."""
from __future__ import annotations

import json
import math

from panda3d.bullet import BulletBoxShape, BulletRigidBodyNode
from panda3d.core import BitMask32, NodePath, Point3, TransparencyAttrib, Vec3

from .. import config as C
from ..config import LEVELS, PROPS, path_str


class Room:
    def __init__(self, rid, data, root):
        self.id = rid
        self.name = data["name"]
        self.rect = data["rect"]
        self.h = data["h"]
        self.visible = data["visible"]
        self.node = root.attach_new_node(f"roomgrp_{rid}")

    def contains(self, x, y, margin=0.0):
        x0, y0, x1, y1 = self.rect
        return x0 - margin <= x <= x1 + margin and y0 - margin <= y <= y1 + margin


class Level:
    def __init__(self, base, world, name="awakening"):
        self.base = base
        self.world = world
        self.dir = LEVELS / name
        self.data = json.loads((self.dir / "layout.json").read_text())
        self.root = base.render.attach_new_node(f"level_{name}")
        self.rooms = {k: Room(k, v, self.root) for k, v in self.data["rooms"].items()}
        self.shared = self.root.attach_new_node("shared")
        self.prop_nodes: list[NodePath] = []
        self.named_props: dict[str, list[NodePath]] = {}
        self.colliders: list[dict] = []
        self.stats = dict(prop_instances=0, unique_models=0, colliders=0)
        self._load_architecture()
        self._load_props()
        self._build_static_colliders()
        self.current_room = None

    # -------------------------------------------------------------- loading
    def _load_architecture(self):
        arch = self.base.loader.load_model(path_str(self.dir / "architecture.glb"))
        for rid, room in self.rooms.items():
            n = arch.find(f"**/room_{rid}")
            if not n.is_empty():
                n.reparent_to(room.node)
        for name in ("stairs",):
            n = arch.find(f"**/{name}")
            if not n.is_empty():
                n.reparent_to(self.rooms["R8"].node)
        frames = arch.find("**/door_frames")
        if not frames.is_empty():
            frames.reparent_to(self.shared)
        self.custom = self.base.loader.load_model(path_str(self.dir / "custom_props.glb"))
        self.custom.detach_node()

    def room_at(self, x, y, margin=0.0):
        for r in self.rooms.values():
            if r.contains(x, y, margin):
                return r
        return None

    def custom_prop(self, name) -> NodePath | None:
        n = self.custom.find(f"**/{name}")
        return None if n.is_empty() else n

    def _model(self, entry, cache):
        key = (entry["src"], entry["model"])
        if key in cache:
            return cache[key]
        if entry["src"] == "custom":
            src = self.custom_prop(entry["model"])
            if src is None:
                cache[key] = None
                return None
            m = NodePath(entry["model"])
            src.copy_to(m)
            # the glTF node carries no transform for props (built at origin)
            for c in m.get_children():
                c.set_pos(0, 0, 0)
                c.set_hpr(0, 0, 0)
        else:
            p = PROPS / f"{entry['model']}.glb"
            m = self.base.loader.load_model(path_str(p)) if p.exists() else None
        if m is not None:
            m.flatten_strong() if entry["src"] == "custom" else m.flatten_medium()
        cache[key] = m
        return m

    def _load_props(self):
        cache = {}
        tops = {}
        for e in self.data["props"]:
            m = self._model(e, cache)
            if m is None:
                continue
            x, y, z = e["pos"]
            room = self.room_at(x, y, 0.15)
            parent = room.node if room else self.shared
            inst = parent.attach_new_node(f"prop_{e['model']}")
            m.instance_to(inst)                     # geometry shared across placements
            inst.set_pos(x, y, z)
            inst.set_h(e["h"])
            inst.set_scale(e["scale"])
            if e.get("on_top_of"):
                tops.setdefault(e["on_top_of"], []).append(inst)
            if e.get("hidden"):
                inst.hide()
            self.prop_nodes.append(inst)
            self.named_props.setdefault(e["model"], []).append(inst)
            if e.get("solid"):
                lo, hi = m.get_tight_bounds()
                if lo is not None:
                    self.colliders.append(self._obb_collider(inst, lo, hi, e["scale"]))
        # resting props on top of furniture
        for base_model, items in tops.items():
            for it in items:
                best, bd = None, 9e9
                for cand in self.named_props.get(base_model, []):
                    d = (cand.get_pos() - it.get_pos()).length()
                    if d < bd:
                        best, bd = cand, d
                if best is not None:
                    lo, hi = best.get_tight_bounds(self.base.render)
                    it.set_z(hi.z + 0.002)
        self.stats["prop_instances"] = len(self.prop_nodes)
        self.stats["unique_models"] = len([v for v in cache.values() if v is not None])

    def _obb_collider(self, inst, lo, hi, scale):
        c = (lo + hi) * 0.5
        half = (hi - lo) * 0.5 * scale
        world_c = self.base.render.get_relative_point(inst, c / scale if scale else c)
        return dict(center=world_c, half=Vec3(max(half.x, 0.03), max(half.y, 0.03), max(half.z, 0.03)),
                    h=inst.get_h(), tag="prop")

    def _build_static_colliders(self):
        self.static_np = self.root.attach_new_node("static_colliders")
        for c in self.data["colliders"]:
            if "center" in c:          # oriented box (e.g. stair ramps)
                self.colliders.append(dict(center=Point3(*c["center"]), half=Vec3(*c["half"]),
                                           h=c.get("h", 0.0), p=c.get("p", 0.0), tag=c["tag"]))
                continue
            lo, hi = Vec3(*c["min"]), Vec3(*c["max"])
            self.colliders.append(dict(center=Point3((lo + hi) * 0.5), half=(hi - lo) * 0.5, h=0.0, tag=c["tag"]))
        for c in self.colliders:
            node = BulletRigidBodyNode(f"col_{c['tag']}")
            node.add_shape(BulletBoxShape(c["half"]))
            node.set_into_collide_mask(BitMask32.bit(C.BIT_WORLD))
            np_ = self.static_np.attach_new_node(node)
            np_.set_pos(c["center"])
            np_.set_hpr(c["h"], c.get("p", 0.0), 0.0)
            self.world.attach_rigid_body(node)
        self.stats["colliders"] = len(self.colliders)

    # -------------------------------------------------------------- visibility
    def update_visibility(self, x, y):
        room = self.room_at(x, y, 0.05) or self.current_room
        if room is None or room is self.current_room:
            return False
        self.current_room = room
        show = {room.id, *room.visible}
        for rid, r in self.rooms.items():
            if rid in show:
                r.node.show()
            else:
                r.node.hide()
        return True

    def show_all(self):
        for r in self.rooms.values():
            r.node.show()
        self.current_room = None
