"""Inventory and item definitions — pure logic (unit-tested)."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ItemDef:
    id: str
    name: str
    description: str
    kind: str                 # key | consumable | tool
    stack: int = 1
    takes_slot: bool = True


ITEMS = {
    "flashlight": ItemDef("flashlight", "Flashlight",
                          "A heavy aluminium flashlight. The beam lets you see — and lets you be seen.", "tool"),
    "battery": ItemDef("battery", "Batteries",
                       "Two C-cell batteries. Restores half a charge to the flashlight.", "consumable", stack=4),
    "bandage": ItemDef("bandage", "Bandage",
                       "Sterile compression bandage. Restores 40 health.", "consumable", stack=3),
    "keycard": ItemDef("keycard", "Keycard — M. Okafor",
                       "Calder Institute clinical staff card. LEVEL 2 ACCESS.", "key", takes_slot=False),
    "recorder": ItemDef("recorder", "Cassette Recorder",
                        "The recorder from your bedside. One tape. One message.", "key", takes_slot=False),
    "radio": ItemDef("radio", "Handheld Radio",
                     "A battered two-way radio from the terrace guard post. Someone is still transmitting.", "key",
                     takes_slot=False),
}


class Inventory:
    SLOTS = 6

    def __init__(self) -> None:
        self.items: dict[str, int] = {}
        self.documents: list[str] = []          # read document ids, in order

    def slots_used(self) -> int:
        return sum(1 for i in self.items if ITEMS[i].takes_slot)

    def can_add(self, item_id: str, qty: int = 1) -> bool:
        d = ITEMS[item_id]
        if item_id in self.items:
            return self.items[item_id] + qty <= d.stack
        return (not d.takes_slot) or self.slots_used() < self.SLOTS

    def add(self, item_id: str, qty: int = 1) -> bool:
        if not self.can_add(item_id, qty):
            return False
        self.items[item_id] = self.items.get(item_id, 0) + qty
        return True

    def has(self, item_id: str) -> bool:
        return self.items.get(item_id, 0) > 0

    def count(self, item_id: str) -> int:
        return self.items.get(item_id, 0)

    def remove(self, item_id: str, qty: int = 1) -> bool:
        if self.items.get(item_id, 0) < qty:
            return False
        self.items[item_id] -= qty
        if self.items[item_id] <= 0:
            del self.items[item_id]
        return True

    def add_document(self, doc_id: str) -> bool:
        if doc_id in self.documents:
            return False
        self.documents.append(doc_id)
        return True

    def listing(self) -> list[tuple[ItemDef, int]]:
        order = ["flashlight", "battery", "bandage", "keycard", "recorder"]
        return [(ITEMS[i], self.items[i]) for i in sorted(self.items, key=lambda k: order.index(k) if k in order else 99)]

    def to_dict(self) -> dict:
        return dict(items=dict(self.items), documents=list(self.documents))

    def from_dict(self, d: dict) -> None:
        self.items = {k: int(v) for k, v in d.get("items", {}).items() if k in ITEMS}
        self.documents = list(d.get("documents", []))
