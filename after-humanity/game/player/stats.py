"""Health and stamina — pure logic (no engine dependencies, unit-tested)."""
from __future__ import annotations


class Stats:
    MAX_HEALTH = 100.0
    MAX_STAMINA = 100.0
    SPRINT_COST = 17.0          # per second
    REGEN = 15.0                # per second, after the delay
    REGEN_DELAY = 1.0
    EXHAUST_RECOVER = 35.0      # can't sprint again until stamina is back here
    INVULN_AFTER_HIT = 0.6

    def __init__(self) -> None:
        self.health = self.MAX_HEALTH
        self.stamina = self.MAX_STAMINA
        self.exhausted = False
        self._since_use = 99.0
        self._invuln = 0.0
        self.dead = False

    # stamina
    def can_sprint(self) -> bool:
        return not self.exhausted and self.stamina > 0.0

    def drain(self, amount: float) -> bool:
        """Spend stamina; returns False if there wasn't enough (action refused)."""
        if self.stamina <= 0.0 or (self.exhausted and amount > 0):
            return False
        self.stamina = max(0.0, self.stamina - amount)
        self._since_use = 0.0
        if self.stamina <= 0.0:
            self.exhausted = True
        return True

    def update(self, dt: float, sprinting: bool) -> None:
        self._invuln = max(0.0, self._invuln - dt)
        if sprinting and self.can_sprint():
            self.drain(self.SPRINT_COST * dt)
        else:
            self._since_use += dt
            if self._since_use >= self.REGEN_DELAY:
                rate = self.REGEN * (0.6 if self.health < 35 else 1.0)
                self.stamina = min(self.MAX_STAMINA, self.stamina + rate * dt)
        if self.exhausted and self.stamina >= self.EXHAUST_RECOVER:
            self.exhausted = False

    # health
    def damage(self, amount: float) -> bool:
        """Apply damage; returns True if it landed (not during i-frames)."""
        if self.dead or self._invuln > 0.0:
            return False
        self.health = max(0.0, self.health - amount)
        self._invuln = self.INVULN_AFTER_HIT
        if self.health <= 0.0:
            self.dead = True
        return True

    def heal(self, amount: float) -> float:
        before = self.health
        self.health = min(self.MAX_HEALTH, self.health + amount)
        return self.health - before

    def to_dict(self) -> dict:
        return dict(health=self.health, stamina=self.stamina)

    def from_dict(self, d: dict) -> None:
        self.health = float(d.get("health", self.MAX_HEALTH))
        self.stamina = float(d.get("stamina", self.MAX_STAMINA))
        self.dead = self.health <= 0
        self.exhausted = False
