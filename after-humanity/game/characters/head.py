"""Runtime head / neck tracking on top of the body animation (Category 1.2).

The Category 1.2 rigs carry two extra joints with no skin weights and no animation keys:
``neck_look`` (between spine_03 and neck_01) and ``head_look`` (between neck_01 and head).  This module
controls them, so a look-at offset is *added* to whatever the body clip does with the neck and head:

* the target direction is measured in the torso frame (spine_03's current pose), so the character can
  look at the player without turning the whole body, while walking or kneeling
* the clip's own head direction is measured each frame (the exposed head joint minus the offset applied
  last frame) and only the difference is added, within anatomical limits:
  yaw +-70 deg, pitch -35 (down) .. +25 (up) for neck + head together (neck 40 %, head 60 %)
* a critically damped spring moves the head (natural frequency ``omega``, ~0.6 s to settle), while the
  eyes (FaceRig.look_at, ~0.05 s) get there first: the eyes lead, the head follows
* speech adds a small nod / tilt pattern (``speaking_for``)

Nothing here moves the character's root, so navigation, perception, attack timing and collision are
untouched.  On rigs without the look joints (older assets) ``available`` is False and update() is a no-op.

Quaternion convention (Panda3D): q1 * q2 applies q1 then q2; positive rotation about +Z turns +Y towards -X
(the character's left).  A joint's local rotation q_l maps joint -> parent; with p the parent's current net
rotation (parent -> character space), an extra rotation D expressed in character space is applied as
q_l' = q_l * p * D * p^-1.
"""
from __future__ import annotations

import math

from panda3d.core import Quat, Vec3

YAW_LIMIT = 70.0
PITCH_UP = 25.0
PITCH_DOWN = -35.0
NECK_SHARE = 0.4


def _axis_quat(deg, axis):
    q = Quat()
    q.set_from_axis_angle(deg, axis)
    return q


def _rot_quat(mat):
    q = Quat()
    q.set_from_matrix(mat.get_upper_3())
    q.normalize()
    return q


def _rest_nets(bundle, names):
    """Rest (bind) rotation of the named joints in character space: the joints' default local
    matrices composed from the bundle root down (Panda3D row-vector order: net = local * parent_net)."""
    from panda3d.core import CharacterJoint, Mat4
    out = {}

    def walk(group, parent_net):
        for i in range(group.get_num_children()):
            ch = group.get_child(i)
            net = parent_net
            if isinstance(ch, CharacterJoint):
                net = Mat4(ch.get_default_value()) * parent_net
                if ch.get_name() in names:
                    out[ch.get_name()] = _rot_quat(net)
            walk(ch, net)
    walk(bundle, Mat4(bundle.get_root_xform()))
    return out


class HeadTracker:
    def __init__(self, actor, omega: float = 7.0, max_yaw: float = YAW_LIMIT, part: str = "modelRoot", face=None):
        self.actor = actor
        self.face = face                   # FaceRig: its lip-sync track also drives the speech nod
        self.omega = omega
        self.max_yaw = max_yaw
        self.target = None                 # world-space point (Point3) or None
        self.weight = 1.0                  # 0..1 blend of the tracking (cinematics can fade it)
        self.yaw = self.pitch = 0.0        # current offsets (deg)
        self.vyaw = self.vpitch = 0.0
        self.applied = (0.0, 0.0)
        self.t = 0.0
        self.speak_t = 0.0
        self.cost_ms = 0.0
        names = {j.get_name() for j in actor.get_joints(partName=part)}
        self.available = {"neck_look", "head_look", "spine_03", "neck_01", "head"} <= names
        if not self.available:
            return
        self.c_neck = actor.control_joint(None, part, "neck_look")
        self.c_head = actor.control_joint(None, part, "head_look")
        self.q_neck0 = Quat(self.c_neck.get_quat())
        self.q_head0 = Quat(self.c_head.get_quat())
        self.spine = actor.expose_joint(None, part, "spine_03")
        self.neck = actor.expose_joint(None, part, "neck_01")
        self.head = actor.expose_joint(None, part, "head")
        self.char = self.spine.get_parent()
        rest = _rest_nets(actor.get_part_bundle(part), ("spine_03", "head"))
        self.q_spine_rest_inv = Quat(rest["spine_03"])
        self.q_spine_rest_inv.invert_in_place()
        self.q_head_rest_inv = Quat(rest["head"])
        self.q_head_rest_inv.invert_in_place()

    # ------------------------------------------------------------------ control
    def set_target(self, point) -> None:
        self.target = point

    def speaking_for(self, seconds: float) -> None:
        self.speak_t = max(self.speak_t, seconds)

    def reset(self) -> None:
        self.yaw = self.pitch = self.vyaw = self.vpitch = 0.0

    # ------------------------------------------------------------------ helpers
    def _basis(self):
        """Torso forward / up / left in character space (rest torso faces the actor's +Y)."""
        fwd0 = self.char.get_relative_vector(self.actor, Vec3(0, 1, 0))
        up0 = self.char.get_relative_vector(self.actor, Vec3(0, 0, 1))
        q_t = self.q_spine_rest_inv * self.spine.get_quat(self.char)
        fwd, up = q_t.xform(fwd0), q_t.xform(up0)
        fwd.normalize()
        up = up - fwd * up.dot(fwd)
        up.normalize()
        left = up.cross(fwd)
        left.normalize()
        return fwd, up, left, fwd0

    @staticmethod
    def _angles(d, fwd, up, left):
        y = math.degrees(math.atan2(d.dot(left), d.dot(fwd)))
        p = math.degrees(math.asin(max(-1.0, min(1.0, d.dot(up)))))
        return y, p

    def measured_head_angles(self):
        """(yaw, pitch) of the head relative to the torso, as currently posed (clip + offsets)."""
        fwd, up, left, fwd0 = self._basis()
        q_h = self.q_head_rest_inv * self.head.get_quat(self.char)
        d = q_h.xform(fwd0)
        d.normalize()
        return self._angles(d, fwd, up, left)

    # ------------------------------------------------------------------ per frame
    def update(self, dt: float) -> None:
        if not self.available:
            return
        import time as _t
        t0 = _t.perf_counter()
        self.t += dt
        self.speak_t = max(0.0, self.speak_t - dt)
        if self.face is not None and getattr(self.face, "speaking", False):
            self.speak_t = max(self.speak_t, 0.3)
        fwd, up, left, fwd0 = self._basis()
        ty = tp = 0.0
        if self.target is not None and self.weight > 0.0:
            piv = self.head.get_pos(self.char) + up * 0.08
            d = self.char.get_relative_point(self.actor.get_top(), self.target) - piv
            if d.length() > 1e-3:
                d.normalize()
                want_y, want_p = self._angles(d, fwd, up, left)
                hy, hp = self.measured_head_angles()
                anim_y, anim_p = hy - self.applied[0], hp - self.applied[1]
                lim_y = self.max_yaw
                tot_y = max(-lim_y, min(lim_y, want_y))
                tot_p = max(PITCH_DOWN, min(PITCH_UP, want_p))
                # beyond the limit the head stops; far behind the character it eases back to the front
                if abs(want_y) > 120.0:
                    tot_y *= max(0.0, (170.0 - abs(want_y)) / 50.0)
                ty = max(-lim_y, min(lim_y, tot_y - anim_y)) * self.weight
                tp = max(PITCH_DOWN, min(PITCH_UP, tot_p - anim_p)) * self.weight
        # critically damped spring (eyes lead: FaceRig's gaze converges ~10x faster)
        k, c = self.omega * self.omega, 2.0 * self.omega
        dt_ = min(dt, 0.05)
        self.vyaw += (k * (ty - self.yaw) - c * self.vyaw) * dt_
        self.vpitch += (k * (tp - self.pitch) - c * self.vpitch) * dt_
        self.yaw += self.vyaw * dt_
        self.pitch += self.vpitch * dt_
        nod_p = nod_y = 0.0
        if self.speak_t > 0.0:
            env = min(1.0, self.speak_t / 0.4)
            nod_p = env * (2.2 * math.sin(self.t * 2 * math.pi * 1.3) + 0.9 * math.sin(self.t * 2 * math.pi * 3.1))
            nod_y = env * 1.2 * math.sin(self.t * 2 * math.pi * 0.7 + 1.0)
        yaw, pitch = self.yaw + nod_y, self.pitch + nod_p
        self.applied = (yaw, pitch)
        pitch_axis = fwd.cross(up)
        for ctrl, q0, parent, share in ((self.c_neck, self.q_neck0, self.spine, NECK_SHARE),
                                        (self.c_head, self.q_head0, self.neck, 1.0 - NECK_SHARE)):
            qy = _axis_quat(yaw * share, up)
            D = qy * _axis_quat(pitch * share, qy.xform(pitch_axis))
            p = parent.get_quat(self.char)
            pinv = Quat(p)
            pinv.invert_in_place()
            ctrl.set_quat(q0 * p * D * pinv)
        self.cost_ms = (_t.perf_counter() - t0) * 1000.0
