"""Input mapping: keyboard/mouse, plus a virtual channel for the automated test bot.

Gameplay code only asks for *actions* (move axes, look delta, held/pressed
actions); it never reads raw keys, so the bot drives the game through exactly
the same code path as a human player.
"""
from __future__ import annotations

from panda3d.core import WindowProperties

KEYMAP = {
    "forward": ["w", "arrow_up"], "back": ["s", "arrow_down"],
    "left": ["a", "arrow_left"], "right": ["d", "arrow_right"],
    "sprint": ["shift", "lshift", "rshift"], "crouch": ["control", "lcontrol", "c"],
    "jump": ["space"], "interact": ["e", "mouse1"], "flashlight": ["f"],
    "shove": ["mouse3", "q"], "inventory": ["tab", "i"], "pause": ["escape"],
    "heal": ["h"], "objective": ["j"], "debug": ["f3"], "screenshot": ["f12"],
    "lever1": ["1"], "lever2": ["2"], "lever3": ["3"], "lever4": ["4"],
    "skip": ["space", "escape", "enter"],
}


class VirtualInput:
    """Programmatic input used by the autoplay bot / tests."""

    def __init__(self) -> None:
        self.move = (0.0, 0.0)        # (strafe, forward) in [-1, 1]
        self.look = (0.0, 0.0)        # degrees this frame (yaw, pitch)
        self.held: set[str] = set()
        self.pressed: set[str] = set()

    def press(self, action: str) -> None:
        self.pressed.add(action)


class InputManager:
    def __init__(self, base, settings) -> None:
        self.base = base
        self.settings = settings
        self.down: dict[str, bool] = {}
        self._pressed: set[str] = set()
        self._frame_pressed: set[str] = set()
        self.virtual: VirtualInput | None = None
        self.mouse_captured = False
        self._look = (0.0, 0.0)
        for action, keys in KEYMAP.items():
            for k in keys:
                base.accept(k, self._on, [action, True])
                base.accept(k + "-up", self._on, [action, False])
        self._center = None
        self._skip_warp = 2

    def _on(self, action: str, state: bool) -> None:
        if state and not self.down.get(action):
            self._pressed.add(action)
        self.down[action] = state

    # ---------------------------------------------------------------- mouse
    def capture_mouse(self, capture: bool) -> None:
        self.mouse_captured = capture
        win = self.base.win
        if win is None or not hasattr(win, "request_properties"):     # offscreen buffer (tests)
            self.mouse_captured = False
            return
        props = WindowProperties()
        props.set_cursor_hidden(capture)
        props.set_mouse_mode(WindowProperties.M_confined if capture else WindowProperties.M_absolute)
        win.request_properties(props)
        self._skip_warp = 2
        if capture:
            self._recenter()

    def _recenter(self) -> None:
        win = self.base.win
        cx, cy = win.get_x_size() // 2, win.get_y_size() // 2
        self._center = (cx, cy)
        win.move_pointer(0, cx, cy)

    # ---------------------------------------------------------------- frame
    def begin_frame(self) -> None:
        """Latch per-frame state: called once at the start of every game frame."""
        self._frame_pressed = self._pressed
        self._pressed = set()
        yaw = pitch = 0.0
        if self.mouse_captured and self.base.win is not None and self.base.win.get_pointer(0).get_in_window():
            ptr = self.base.win.get_pointer(0)
            if self._center is None:
                self._recenter()
            dx, dy = ptr.get_x() - self._center[0], ptr.get_y() - self._center[1]
            if self._skip_warp > 0:
                self._skip_warp -= 1
                dx = dy = 0
            s = self.settings.mouse_sensitivity
            yaw, pitch = -dx * s, -dy * s * (-1 if self.settings.invert_y else 1)
            self._recenter()
        if self.virtual is not None:
            vy, vp = self.virtual.look
            yaw += vy
            pitch += vp
            self._frame_pressed |= self.virtual.pressed
            self.virtual.pressed = set()
            self.virtual.look = (0.0, 0.0)
        self._look = (yaw, pitch)

    def look_delta(self) -> tuple[float, float]:
        return self._look

    def move_axes(self) -> tuple[float, float]:
        x = (1.0 if self.held("right") else 0.0) - (1.0 if self.held("left") else 0.0)
        y = (1.0 if self.held("forward") else 0.0) - (1.0 if self.held("back") else 0.0)
        if self.virtual is not None and (self.virtual.move[0] or self.virtual.move[1]):
            x, y = self.virtual.move
        return x, y

    def held(self, action: str) -> bool:
        if self.virtual is not None and action in self.virtual.held:
            return True
        return bool(self.down.get(action))

    def pressed(self, action: str) -> bool:
        return action in self._frame_pressed

    def consume(self, action: str) -> bool:
        if action in self._frame_pressed:
            self._frame_pressed.discard(action)
            return True
        return False
