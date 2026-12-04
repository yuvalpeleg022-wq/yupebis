"""Dialogue: plays voice lines with subtitles; queues Daniel's barks so they never overlap."""
from __future__ import annotations

import json

from ..config import DIALOGUE


class DialogueManager:
    def __init__(self, game):
        self.game = game
        self.lines = json.loads((DIALOGUE / "chapter1.json").read_text())
        for extra in sorted(DIALOGUE.glob("chapter[2-9].json")):        # later chapters (ids are prefixed c2_ ...)
            self.lines.update({k: v for k, v in json.loads(extra.read_text()).items() if not k.startswith("_")})
        self.queue: list[tuple[str, dict]] = []
        self.busy_t = 0.0
        self.spoken: list[str] = []

    def text(self, line_id):
        return self.lines.get(line_id, {}).get("text", "")

    def say(self, line_id, source=None, speaker=None, queue=True, volume=1.0) -> float:
        """Play a line now (positional if `source` node given).  Returns its duration."""
        info = self.lines.get(line_id, {})
        speaker = speaker or info.get("speaker", "")
        if speaker == "daniel" and queue and self.busy_t > 0.0:
            if all(q[0] != line_id for q in self.queue):
                self.queue.append((line_id, dict(source=source, speaker=speaker, volume=volume)))
            return self.game.audio.length(line_id)
        dur = self.game.audio.length(line_id) or 2.5
        if source is not None:
            self.game.audio.play(line_id, volume, node=source, min_dist=1.6)
        else:
            self.game.audio.play(line_id, volume)
        self.game.hud.subtitle_show(info.get("text", ""), dur + 0.4, speaker)
        self.spoken.append(line_id)
        if speaker == "daniel":
            self.busy_t = dur + 0.25
        self.game.events.emit("line_spoken", line=line_id)
        return dur

    def update(self, dt):
        self.busy_t = max(0.0, self.busy_t - dt)
        if self.busy_t <= 0.0 and self.queue:
            line_id, kw = self.queue.pop(0)
            self.say(line_id, queue=False, **kw)
