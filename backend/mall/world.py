"""Dynamic environment: clock, crowds, stock, discounts, closures, power and escalators."""

from __future__ import annotations

import copy
import random

from .data import CATALOG, FLOORS, SHOP_INDEX, MOVIE_SHOWTIMES


def hhmm(minutes: float) -> str:
    minutes = int(round(minutes))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_hhmm(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


class MallWorld:
    """The environment agents observe.  Everything here is ground truth;
    agents only learn about it through observation, tools or messages."""

    def __init__(self, seed: int = 7, start: str = "18:00", day: str = "Chaand Raat"):
        self.rng = random.Random(seed)
        self.seed = seed
        self.day = day
        self.clock = parse_hhmm(start)
        self.stock = {iid: it["stock"] for iid, it in CATALOG.items()}
        self.closed_until: dict[str, int] = {}
        self.closed_reason: dict[str, str] = {}
        self.discounts: dict[str, dict] = {}
        self.escalators = {"E1": True, "E2": True}
        self.power = "grid"
        self.lift_queue_min = 0.0
        self.crowd = {f"F{f['id']}": 0.45 for f in FLOORS}
        self.crowd.update({sid: 0.35 for sid in SHOP_INDEX})
        self.crowd["food_court"] = 0.55
        self.movie_showtimes = list(MOVIE_SHOWTIMES)
        self.history: list[dict] = []

    # ------------------------------------------------------------------ queries
    def now(self) -> str:
        return hhmm(self.clock)

    def is_open(self, shop_id: str, at: float | None = None) -> bool:
        t = self.clock if at is None else at
        shop = SHOP_INDEX[shop_id]
        if not (shop["open"] <= t < shop["close"]):
            return False
        until = self.closed_until.get(shop_id)
        return not (until is not None and t < until)

    def price(self, item_id: str) -> int:
        it = CATALOG[item_id]
        d = self.discounts.get(it["shop"])
        if d and self.clock < d["until"]:
            return int(round(it["price"] * (1 - d["pct"] / 100.0), -1))
        return it["price"]

    def in_stock(self, item_id: str, qty: int = 1) -> bool:
        return self.stock.get(item_id, 0) >= qty

    def queue_minutes(self, shop_id: str) -> float:
        c = self.crowd.get(shop_id, 0.3)
        if SHOP_INDEX[shop_id]["category"] in ("food",):
            if SHOP_INDEX[shop_id]["floor"] == 2:      # outlets inside the Level 2 food court share its crowd
                c = max(c, self.crowd["food_court"])
            return round(4 + 30 * c ** 2, 1)
        return round(2 + 10 * c ** 2, 1)

    def item_view(self, item_id: str) -> dict:
        it = CATALOG[item_id]
        return {
            "id": item_id, "name": it["name"], "shop": it["shop"], "shop_name": it["shop_name"],
            "floor": it["floor"], "category": it["category"], "list_price": it["price"],
            "price": self.price(item_id), "per_person": it["per_person"], "tags": it["tags"],
            "quality": it["quality"], "in_stock": self.in_stock(item_id), "shop_open": self.is_open(it["shop"]),
        }

    def snapshot(self) -> dict:
        return {
            "time": self.now(), "day": self.day, "power": self.power,
            "escalators": dict(self.escalators), "lift_queue_min": round(self.lift_queue_min, 1),
            "crowd": {k: round(v, 2) for k, v in self.crowd.items()},
            "closed": {s: {"until": hhmm(t), "reason": self.closed_reason.get(s, "")}
                       for s, t in self.closed_until.items() if t > self.clock},
            "discounts": {s: {"pct": d["pct"], "until": hhmm(d["until"])}
                          for s, d in self.discounts.items() if d["until"] > self.clock},
            "low_stock": [i for i, q in self.stock.items() if q <= 1],
        }

    def clone(self) -> "MallWorld":
        w = copy.copy(self)
        w.rng = random.Random(self.seed + 991)
        for attr in ("stock", "closed_until", "closed_reason", "discounts", "escalators", "crowd", "history"):
            setattr(w, attr, copy.deepcopy(getattr(self, attr)))
        return w

    # ------------------------------------------------------------------ dynamics
    def tick(self, minutes: float = 5.0) -> list[dict]:
        """Advance time and evolve crowds.  Returns notable changes (for observation)."""
        self.clock += minutes
        changes = []
        peak = 1.0 if 19 * 60 <= self.clock <= 21 * 60 + 30 else 0.6   # chaand raat evening peak
        for zone in list(self.crowd):
            target = 0.55 * peak + (0.25 if zone == "food_court" and 19 * 60 + 30 <= self.clock <= 21 * 60 else 0)
            v = self.crowd[zone] + 0.25 * (target - self.crowd[zone]) + self.rng.gauss(0, 0.03)
            self.crowd[zone] = min(1.0, max(0.05, v))
        for s, t in list(self.closed_until.items()):
            if t <= self.clock:
                del self.closed_until[s]
                changes.append({"type": "shop_reopened", "shop": s})
        for s, d in list(self.discounts.items()):
            if d["until"] <= self.clock:
                del self.discounts[s]
                changes.append({"type": "sale_ended", "shop": s})
        if self.power == "grid":
            self.lift_queue_min = max(0.0, self.lift_queue_min - 0.5)
        return changes

    def apply_event(self, ev: dict) -> str:
        """Inject an environment event. Returns a human readable description."""
        kind = ev["type"]
        self.history.append({"time": self.now(), **ev})
        if kind == "load_shedding":
            self.power = "solar_backup"
            self.escalators[ev.get("escalator", "E2")] = False
            self.lift_queue_min = 3.5
            return (f"Load-shedding! Grid power lost - mall on solar back-up. Escalator {ev.get('escalator', 'E2')} "
                    f"stopped, glass-lift queue ~{self.lift_queue_min:.0f} min.")
        if kind == "power_restored":
            self.power = "grid"
            self.escalators = {"E1": True, "E2": True}
            return "WAPDA power restored - all escalators running."
        if kind == "flash_sale":
            shop, pct, dur = ev["shop"], ev.get("pct", 30), ev.get("duration", 25)
            self.discounts[shop] = {"pct": pct, "until": self.clock + dur}
            return f"Flash sale: {SHOP_INDEX[shop]['name']} {pct}% off for {dur} minutes!"
        if kind == "crowd_surge":
            zone = ev.get("zone", "food_court")
            self.crowd[zone] = ev.get("level", 0.95)
            if zone == "food_court":
                for sid, s in SHOP_INDEX.items():
                    if s["category"] == "food":
                        self.crowd[sid] = max(self.crowd[sid], 0.85 if sid not in ("johnny_jugnu", "bundu_khan") else 0.45)
            return f"Crowd surge at {zone.replace('_', ' ')} (level {self.crowd[zone]:.2f})."
        if kind == "shop_closure":
            shop, dur = ev["shop"], ev.get("duration", 20)
            self.closed_until[shop] = self.clock + dur
            self.closed_reason[shop] = ev.get("reason", "temporary closure")
            return f"{SHOP_INDEX[shop]['name']} temporarily closed ({ev.get('reason', 'closure')}) for {dur} min."
        if kind == "stock_out":
            self.stock[ev["item"]] = 0
            return f"{CATALOG[ev['item']]['name']} sold out."
        return f"Unknown event {kind}"

    def buy(self, item_id: str, qty: int = 1) -> tuple[bool, str]:
        it = CATALOG[item_id]
        if not self.is_open(it["shop"]):
            return False, f"{it['shop_name']} is closed right now"
        if not self.in_stock(item_id, 1 if it["per_person"] else qty):
            return False, f"{it['name']} is out of stock"
        self.stock[item_id] -= 1 if it["per_person"] else qty
        return True, "ok"
