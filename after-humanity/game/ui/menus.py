"""Menus and overlays: title, pause, settings, inventory/files, document reader, breaker panel, death, end card."""
from __future__ import annotations

from direct.gui.DirectGui import (DGG, DirectButton, DirectCheckButton, DirectFrame, DirectLabel,
                                  DirectSlider, OnscreenText)
from panda3d.core import TextNode

from ..config import FONTS, GAME_TITLE, VERSION, path_str
from ..inventory.inventory import ITEMS

FG = (0.86, 0.87, 0.84, 1)
DIM = (0.55, 0.58, 0.56, 1)
PANEL = (0.02, 0.025, 0.03, 0.88)


class Screen:
    def __init__(self, game, name):
        self.game = game
        self.root = DirectFrame(frameColor=(0, 0, 0, 0), parent=game.base.aspect2d)
        self.root.set_name(name)
        self.root.hide()
        self.font = game.hud.font
        self.font_reg = game.hud.font_reg
        self.visible = False

    def show(self):
        self.root.show()
        self.visible = True

    def hide(self):
        self.root.hide()
        self.visible = False

    def button(self, text, pos, cmd, scale=0.055, parent=None, args=None):
        return DirectButton(text=text, text_font=self.font, text_fg=FG, text_align=TextNode.A_left,
                            relief=None, scale=scale, pos=(pos[0], 0, pos[1]), command=cmd,
                            extraArgs=args or [], parent=parent or self.root,
                            text_shadow=(0, 0, 0, 1), rolloverSound=None, clickSound=None,
                            pressEffect=1, text_bg=(0, 0, 0, 0))

    def label(self, text, pos, scale=0.05, fg=FG, align=TextNode.A_left, parent=None, font=None, wrap=None):
        return OnscreenText(text=text, pos=pos, scale=scale, fg=fg, align=align, parent=parent or self.root,
                            font=font or self.font_reg, wordwrap=wrap, mayChange=True)


class TitleScreen(Screen):
    def __init__(self, game, has_save: bool):
        super().__init__(game, "title")
        DirectFrame(frameColor=(0, 0, 0, 0.55), frameSize=(-3, 3, -1, 1), parent=self.root)
        self.label(GAME_TITLE, (-1.15, 0.38), 0.13, font=self.font)
        self.label("Chapter One — The Awakening", (-1.15, 0.27), 0.045, DIM)
        y = 0.05
        self.button("New Game", (-1.15, y), game.new_game)
        if has_save:
            y -= 0.1
            self.button("Continue (last checkpoint)", (-1.15, y), game.continue_game)
        y -= 0.1
        self.button("Settings", (-1.15, y), game.open_settings, args=[self])
        y -= 0.1
        self.button("Quit", (-1.15, y), game.quit)
        self.label(VERSION + "  ·  development build",
                   (-1.15, -0.85), 0.026, DIM)


class PauseMenu(Screen):
    def __init__(self, game):
        super().__init__(game, "pause")
        DirectFrame(frameColor=(0, 0, 0, 0.6), frameSize=(-3, 3, -1, 1), parent=self.root)
        self.label("PAUSED", (-1.1, 0.35), 0.09, font=self.font)
        self.button("Resume", (-1.1, 0.15), game.resume)
        self.button("Inventory / Files", (-1.1, 0.05), game.open_inventory)
        self.button("Settings", (-1.1, -0.05), game.open_settings, args=[self])
        self.button("Reload last checkpoint", (-1.1, -0.15), game.reload_checkpoint)
        self.button("Quit to desktop", (-1.1, -0.25), game.quit)
        self.obj = self.label("", (-1.1, -0.45), 0.04, DIM, wrap=40)

    def show(self):
        self.obj.setText("Objective:  " + self.game.director.objective)
        super().show()


class SettingsMenu(Screen):
    def __init__(self, game):
        super().__init__(game, "settings")
        s = game.settings
        DirectFrame(frameColor=PANEL, frameSize=(-1.0, 1.0, -0.78, 0.78), parent=self.root)
        self.label("SETTINGS", (-0.9, 0.65), 0.07, font=self.font)
        self.rows = []
        y = 0.5

        def slider(title, attr, lo, hi, fmt):
            nonlocal y
            lab = self.label("", (-0.9, y - 0.012), 0.038)
            sl = DirectSlider(range=(lo, hi), value=getattr(s, attr), pageSize=(hi - lo) / 20, scale=0.38,
                              pos=(0.45, 0, y), parent=self.root, thumb_relief=DGG.FLAT,
                              thumb_frameColor=(0.8, 0.8, 0.78, 1), frameColor=(0.2, 0.2, 0.2, 1))

            def upd():
                setattr(s, attr, float(sl["value"]))
                lab.setText(f"{title}:  {fmt(getattr(s, attr))}")
                game.apply_settings()
            sl["command"] = upd
            upd()
            y -= 0.1

        slider("Mouse sensitivity", "mouse_sensitivity", 0.02, 0.4, lambda v: f"{v:.2f}")
        slider("Field of view", "fov", 60, 100, lambda v: f"{v:.0f}°")
        slider("Head bob", "head_bob", 0.0, 1.5, lambda v: f"{v:.2f}")
        slider("Brightness", "brightness", -1.0, 1.5, lambda v: f"{v:+.1f}")
        slider("Master volume", "master_volume", 0.0, 1.0, lambda v: f"{int(v * 100)}%")
        slider("Ambience volume", "ambience_volume", 0.0, 1.0, lambda v: f"{int(v * 100)}%")

        def check(title, attr):
            nonlocal y
            def cb(state):
                setattr(s, attr, bool(state))
                game.apply_settings()
            DirectCheckButton(text=title, text_font=self.font_reg, text_fg=FG, scale=0.04, pos=(-0.62, 0, y),
                              indicatorValue=int(getattr(s, attr)), command=cb, parent=self.root,
                              boxPlacement="right", relief=None, text_align=TextNode.A_left)
            y -= 0.085
        check("Invert mouse Y", "invert_y")
        check("Subtitles", "subtitles")
        check("Show FPS", "show_fps")
        self.q = self.label("", (-0.9, y - 0.02), 0.04)
        for i, q in enumerate(("low", "medium", "high")):
            self.button(q.capitalize(), (-0.25 + i * 0.3, y - 0.02), self.set_quality, 0.045, args=[q])
        y -= 0.1
        self.label("Graphics preset changes shadows and light count; resolution: 1280x720 / 1920x1080 below.",
                   (-0.9, y), 0.027, DIM, wrap=60)
        y -= 0.07
        for i, res in enumerate(((1280, 720), (1600, 900), (1920, 1080))):
            self.button(f"{res[0]}x{res[1]}", (-0.9 + i * 0.4, y), self.set_res, 0.04, args=[res])
        self.button("Back", (-0.9, -0.7), self.back)
        self.came_from = None
        self._refresh_q()

    def set_quality(self, q):
        self.game.settings.quality = q
        self.game.apply_settings(quality_changed=True)
        self._refresh_q()

    def set_res(self, res):
        self.game.settings.resolution = list(res)
        self.game.apply_settings(resolution_changed=True)

    def _refresh_q(self):
        self.q.setText(f"Quality:  {self.game.settings.quality.upper()}")

    def back(self):
        self.game.settings.save()
        self.hide()
        if self.came_from is not None:
            self.came_from.show()


class InventoryScreen(Screen):
    def __init__(self, game):
        super().__init__(game, "inventory")
        DirectFrame(frameColor=PANEL, frameSize=(-1.25, 1.25, -0.8, 0.8), parent=self.root)
        self.label("INVENTORY", (-1.15, 0.67), 0.065, font=self.font)
        self.label("FILES", (0.15, 0.67), 0.065, font=self.font)
        self.item_widgets = []
        self.desc = self.label("", (-1.15, -0.55), 0.036, DIM, wrap=30)
        self.button("Close  [Tab]", (-1.15, -0.72), game.close_inventory, 0.045)
        self.selected = None

    def refresh(self):
        for w in self.item_widgets:
            w.destroy()
        self.item_widgets = []
        g = self.game
        y = 0.52
        for idef, n in g.inventory.listing():
            txt = f"{idef.name}" + (f"  ×{n}" if n > 1 else "")
            self.item_widgets.append(self.button(txt, (-1.15, y), self.select, 0.045, args=[idef.id]))
            y -= 0.085
        y = 0.52
        for doc in g.inventory.documents:
            title = g.level.data["documents"].get(doc, {}).get("title", doc)
            self.item_widgets.append(self.button(title, (0.15, y), g.read_document, 0.04, args=[doc, True]))
            y -= 0.075
        self.desc.setText("Select an item.  Consumables can be used from here.")

    def select(self, item_id):
        self.selected = item_id
        d = ITEMS[item_id]
        extra = ""
        if d.kind == "consumable":
            extra = "\n\n[click again to use]"
            if getattr(self, "_last", None) == item_id:
                self.game.use_item(item_id)
                self.refresh()
                self._last = None
                return
        self._last = item_id
        self.desc.setText(f"{d.name}\n{d.description}{extra}")

    def show(self):
        self.refresh()
        super().show()


class DocumentReader(Screen):
    def __init__(self, game):
        super().__init__(game, "document")
        DirectFrame(frameColor=(0.86, 0.84, 0.77, 0.97), frameSize=(-0.75, 0.75, -0.85, 0.85), parent=self.root)
        doc_font = game.base.loader.load_font(path_str(FONTS / "DejaVuSerif.ttf"))
        doc_font.set_pixels_per_unit(60)
        self.title = OnscreenText(text="", pos=(-0.66, 0.72), scale=0.05, fg=(0.1, 0.1, 0.1, 1),
                                  align=TextNode.A_left, parent=self.root, font=game.hud.font, mayChange=True)
        self.body = OnscreenText(text="", pos=(-0.66, 0.6), scale=0.034, fg=(0.12, 0.12, 0.12, 1),
                                 align=TextNode.A_left, parent=self.root, font=doc_font, wordwrap=38, mayChange=True)
        self.hint = OnscreenText(text="[E] / [Esc]  close", pos=(0.0, -0.8), scale=0.03, fg=(0.3, 0.3, 0.3, 1),
                                 parent=self.root, font=game.hud.font_reg)

    def open(self, title, body):
        self.title.setText(title)
        self.body.setText(body)
        self.show()


class BreakerPanelUI(Screen):
    NAMES = ["MAIN", "BUS A", "BUS B", "BUS C"]

    def __init__(self, game):
        super().__init__(game, "breaker")
        DirectFrame(frameColor=PANEL, frameSize=(-0.8, 0.8, -0.5, 0.5), parent=self.root)
        self.label("BREAKER PANEL — SUBLEVEL B", (-0.7, 0.38), 0.045, font=self.font)
        self.lv = []
        for i, n in enumerate(self.NAMES):
            x = -0.55 + i * 0.37
            self.label(n, (x, 0.2), 0.04, align=TextNode.A_center)
            b = self.button("", (x - 0.06, -0.02), self.toggle, 0.05, args=[i])
            self.lv.append(b)
            self.label(f"[{i + 1}]", (x, -0.18), 0.03, DIM, align=TextNode.A_center)
        self.status = self.label("", (-0.7, -0.33), 0.035, DIM)
        self.label("[Esc] step away", (0.35, -0.42), 0.03, DIM)

    def toggle(self, i):
        self.game.director.toggle_breaker(i)
        self.refresh()

    def refresh(self):
        st = self.game.director.breakers
        for i, b in enumerate(self.lv):
            b["text"] = "ON " if st[i] else "OFF"
            b["text_fg"] = (0.4, 0.95, 0.45, 1) if st[i] else (0.95, 0.35, 0.3, 1)
        gen = "RUNNING" if self.game.director.flags.get("generator_running") else "STOPPED"
        self.status.setText(f"Generator: {gen}")

    def show(self):
        self.refresh()
        super().show()


class DeathScreen(Screen):
    def __init__(self, game):
        super().__init__(game, "death")
        self.t = self.label("", (0, 0.05), 0.09, (0.75, 0.1, 0.08, 1), TextNode.A_center, font=self.font)
        self.s = self.label("Press [E] to return to the last checkpoint", (0, -0.08), 0.04, DIM, TextNode.A_center)

    def show(self):
        self.t.setText("SHE COULDN'T STOP")
        super().show()
