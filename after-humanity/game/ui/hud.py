"""In-game HUD.  Deliberately minimal: most feedback is diegetic (vignette, heartbeat, breathing)."""
from __future__ import annotations

from direct.gui.DirectGui import DirectFrame, OnscreenText
from panda3d.core import TextNode, TransparencyAttrib

from ..config import FONTS, path_str


class HUD:
    def __init__(self, game):
        self.game = game
        base = game.base
        self.font = base.loader.load_font(path_str(FONTS / "Inter-SemiBold.otf"))
        self.font_reg = base.loader.load_font(path_str(FONTS / "Inter-Regular.otf"))
        for f in (self.font, self.font_reg):
            f.set_pixels_per_unit(60)
        self.root = base.aspect2d.attach_new_node("hud")
        self.crosshair = OnscreenText(text="·", pos=(0, -0.012), scale=0.06, fg=(1, 1, 1, 0.55),
                                      parent=self.root, font=self.font)
        self.prompt = OnscreenText(text="", pos=(0, -0.16), scale=0.042, fg=(0.92, 0.92, 0.9, 0.95),
                                   shadow=(0, 0, 0, 0.8), parent=self.root, font=self.font)
        self.bar_bg = DirectFrame(frameColor=(0, 0, 0, 0.5), frameSize=(-0.16, 0.16, -0.006, 0.006),
                                  pos=(0, 0, -0.205), parent=self.root)
        self.bar = DirectFrame(frameColor=(0.85, 0.85, 0.8, 0.9), frameSize=(0, 0.32, -0.006, 0.006),
                               pos=(-0.16, 0, -0.205), parent=self.root)
        self.bar_bg.hide()
        self.bar.hide()
        b2 = base.a2dBottomCenter
        self.subtitle = OnscreenText(text="", pos=(0, 0.2), scale=0.045, fg=(1, 1, 1, 1), shadow=(0, 0, 0, 1),
                                     parent=b2, font=self.font_reg, wordwrap=34)
        self.sub_t = 0.0
        tl = base.a2dTopLeft
        self.objective = OnscreenText(text="", pos=(0.08, -0.12), scale=0.04, fg=(0.85, 0.88, 0.85, 1),
                                      align=TextNode.A_left, shadow=(0, 0, 0, 1), parent=tl, font=self.font)
        self.objective_label = OnscreenText(text="", pos=(0.08, -0.07), scale=0.028, fg=(0.6, 0.65, 0.62, 1),
                                            align=TextNode.A_left, parent=tl, font=self.font)
        self.obj_t = 0.0
        self.hint = OnscreenText(text="", pos=(0, 0.12), scale=0.034, fg=(0.75, 0.78, 0.75, 1),
                                 shadow=(0, 0, 0, 1), parent=base.a2dBottomCenter, font=self.font_reg)
        self.hint_t = 0.0
        self.note = OnscreenText(text="", pos=(-0.08, 0.1), scale=0.036, fg=(0.9, 0.9, 0.85, 1),
                                 align=TextNode.A_right, shadow=(0, 0, 0, 1), parent=base.a2dBottomRight,
                                 font=self.font_reg)
        self.note_t = 0.0
        bl = base.a2dBottomLeft
        self.stam_bg = DirectFrame(frameColor=(0, 0, 0, 0.35), frameSize=(0, 0.42, 0, 0.012),
                                   pos=(0.08, 0, 0.1), parent=bl)
        self.stam = DirectFrame(frameColor=(0.75, 0.8, 0.75, 0.8), frameSize=(0, 0.42, 0, 0.012),
                                pos=(0.08, 0, 0.1), parent=bl)
        self.hp_bg = DirectFrame(frameColor=(0, 0, 0, 0.35), frameSize=(0, 0.42, 0, 0.012),
                                 pos=(0.08, 0, 0.125), parent=bl)
        self.hp = DirectFrame(frameColor=(0.7, 0.12, 0.1, 0.85), frameSize=(0, 0.42, 0, 0.012),
                              pos=(0.08, 0, 0.125), parent=bl)
        self.batt = OnscreenText(text="", pos=(0.08, 0.15), scale=0.028, fg=(0.7, 0.72, 0.7, 0.9),
                                 align=TextNode.A_left, parent=bl, font=self.font_reg)
        self.bars_t = 0.0
        self.fps = OnscreenText(text="", pos=(-0.05, -0.06), scale=0.03, fg=(0.6, 1, 0.6, 1),
                                align=TextNode.A_right, parent=base.a2dTopRight, mayChange=True, font=self.font_reg)
        self.fps.hide() if not game.settings.show_fps else None
        self.center_text = OnscreenText(text="", pos=(0, 0.05), scale=0.08, fg=(0.85, 0.85, 0.82, 1),
                                        parent=self.root, font=self.font)
        self.center_sub = OnscreenText(text="", pos=(0, -0.05), scale=0.04, fg=(0.7, 0.7, 0.68, 1),
                                       parent=self.root, font=self.font_reg)

    # ---------------------------------------------------------------- api
    def set_prompt(self, text, progress=None):
        self.prompt.setText(text or "")
        if progress is None:
            self.bar_bg.hide()
            self.bar.hide()
        else:
            self.bar_bg.show()
            self.bar.show()
            self.bar["frameSize"] = (0, 0.32 * progress, -0.006, 0.006)

    def subtitle_show(self, text, seconds, speaker=None):
        if not self.game.settings.subtitles:
            return
        name = {"daniel": "DANIEL", "okafor": "WOMAN", "recorder": "RECORDER", "broadcast": "BROADCAST",
                "reyes": "REYES (RECORDING)", "radio": "RADIO"}.get(speaker or "", "")
        if speaker == "okafor" and self.game.director.flags.get("okafor_named"):
            name = "OKAFOR"
        self.subtitle.setText(f"{name}:  {text}" if name else text)
        self.sub_t = seconds

    def set_objective(self, text):
        self.objective_label.setText("OBJECTIVE")
        self.objective.setText(text)
        self.obj_t = 7.0
        self.objective.show()
        self.objective_label.show()

    def show_objective(self):
        self.obj_t = 4.0

    def show_hint(self, text, seconds=5.0):
        self.hint.setText(text)
        self.hint_t = seconds

    def notify(self, text, seconds=3.0):
        self.note.setText(text)
        self.note_t = seconds

    def big(self, title, sub="", seconds=None):
        """Centre title card.  With `seconds` it fades in, holds and fades out (Chapter 2 opening);
        without, it stays (Chapter 1 end card)."""
        self.center_text.setText(title)
        self.center_sub.setText(sub)
        self.big_t = seconds
        self.big_len = seconds
        if seconds is None:
            self.center_text.setFg((0.85, 0.85, 0.82, 1))
            self.center_sub.setFg((0.7, 0.7, 0.68, 1))

    def set_visible(self, v):
        self.root.show() if v else self.root.hide()

    # ---------------------------------------------------------------- frame
    def update(self, dt):
        g = self.game
        if getattr(self, "big_t", None) is not None:
            self.big_t -= dt
            el = self.big_len - self.big_t
            a = max(0.0, min(1.0, el / 1.2, self.big_t / 1.5))
            self.center_text.setFg((0.85, 0.85, 0.82, a))
            self.center_sub.setFg((0.7, 0.7, 0.68, a))
            if self.big_t <= 0.0:
                self.big_t = None
                self.center_text.setText("")
                self.center_sub.setText("")
        self.sub_t -= dt
        if self.sub_t <= 0:
            self.subtitle.setText("")
        self.obj_t -= dt
        a = max(0.0, min(1.0, self.obj_t))
        self.objective.setFg((0.85, 0.88, 0.85, a))
        self.objective_label.setFg((0.6, 0.65, 0.62, a))
        self.hint_t -= dt
        if self.hint_t <= 0:
            self.hint.setText("")
        self.note_t -= dt
        if self.note_t <= 0:
            self.note.setText("")
        st = g.player.stats
        show_bars = st.stamina < 99.5 or st.health < 99.5
        self.bars_t = 2.5 if show_bars else self.bars_t - dt
        vis = self.bars_t > 0 and g.player.enabled
        for w in (self.stam_bg, self.stam, self.hp_bg, self.hp, self.batt):
            w.show() if vis else w.hide()
        self.stam["frameSize"] = (0, 0.42 * st.stamina / st.MAX_STAMINA, 0, 0.012)
        self.stam["frameColor"] = (0.85, 0.5, 0.3, 0.8) if st.exhausted else (0.75, 0.8, 0.75, 0.8)
        self.hp["frameSize"] = (0, 0.42 * st.health / st.MAX_HEALTH, 0, 0.012)
        fl = g.player.flashlight
        self.batt.setText(f"LIGHT {int(fl.battery)}%" if fl.owned else "")
        self.crosshair.show() if g.player.enabled else self.crosshair.hide()
        if g.settings.show_fps:
            self.fps.show()
            self.fps.setText(f"{g.base_fps:5.1f} fps  {g.frame_ms:5.1f} ms")
        else:
            self.fps.hide()
