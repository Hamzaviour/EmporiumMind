"""The shared decision problem every reasoning technique solves:

    "Given a shopper request and the live mall state, choose exactly one product per needed
     category so that the plan is feasible (open shop, in stock, within budget) and maximises
     shopper satisfaction."

Because the problem is small we can compute the exact optimum, which gives an objective
ground truth for measuring the correctness of each prompting technique.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

from ..mall.data import CATALOG, CATEGORY_LABELS, SHOP_INDEX
from ..mall.world import MallWorld


@dataclass
class ShoppingRequest:
    needs: list[str]
    budget: int
    party_size: int = 1
    like_tags: list[str] = field(default_factory=list)
    avoid_tags: list[str] = field(default_factory=list)
    fav_brands: list[str] = field(default_factory=list)      # shop ids
    avoid_crowds: bool = False
    utterance: str = ""

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d: dict) -> "ShoppingRequest":
        keys = ShoppingRequest.__dataclass_fields__.keys()
        return ShoppingRequest(**{k: v for k, v in d.items() if k in keys})


class PlanningTask:
    def __init__(self, request: ShoppingRequest, world: MallWorld, task_id: str = "live", title: str = ""):
        self.request = request
        self.world = world
        self.task_id = task_id
        self.title = title or task_id
        self._optimal = None

    # ------------------------------------------------------------------ economics
    def qty(self, item_id: str) -> int:
        return self.request.party_size if CATALOG[item_id]["per_person"] else 1

    def cost(self, item_id: str) -> int:
        return self.world.price(item_id) * self.qty(item_id)

    def available(self, item_id: str) -> bool:
        it = CATALOG[item_id]
        return self.world.is_open(it["shop"]) and self.world.in_stock(item_id)

    def item_utility(self, item_id: str) -> float:
        it, r = CATALOG[item_id], self.request
        u = 10.0 * it["quality"]
        u += 2.5 * len(set(it["tags"]) & set(r.like_tags))
        u -= 5.0 * len(set(it["tags"]) & set(r.avoid_tags))
        if it["shop"] in r.fav_brands:
            u += 4.0
        if r.avoid_crowds and self.world.crowd.get(it["shop"], 0) > 0.7:
            u -= 3.0
        return round(u, 3)

    def candidates(self, category: str, only_available: bool = False):
        out = []
        for it in CATALOG.values():
            if it["category"] != category:
                continue
            if only_available and not self.available(it["id"]):
                continue
            v = self.world.item_view(it["id"])
            v["cost_for_party"] = self.cost(it["id"])
            v["qty"] = self.qty(it["id"])
            v["crowd"] = round(self.world.crowd.get(it["shop"], 0), 2)
            out.append(v)
        return out

    # ------------------------------------------------------------------ evaluation
    def validate(self, plan: dict[str, str]) -> dict:
        issues, total, util = [], 0, 0.0
        for cat in self.request.needs:
            iid = plan.get(cat)
            if not iid:
                issues.append({"kind": "missing", "category": cat, "msg": f"No item chosen for {CATEGORY_LABELS[cat]}"})
                continue
            if iid not in CATALOG or CATALOG[iid]["category"] != cat:
                issues.append({"kind": "invalid_item", "category": cat, "msg": f"'{iid}' is not a valid {cat} item"})
                continue
            it = CATALOG[iid]
            if not self.world.is_open(it["shop"]):
                issues.append({"kind": "shop_closed", "category": cat, "item": iid,
                               "msg": f"{it['shop_name']} is closed"})
            if not self.world.in_stock(iid):
                issues.append({"kind": "out_of_stock", "category": cat, "item": iid, "msg": f"{it['name']} is out of stock"})
            total += self.cost(iid)
            util += self.item_utility(iid)
            bad = set(it["tags"]) & set(self.request.avoid_tags)
            if bad:
                issues.append({"kind": "preference", "category": cat, "item": iid, "soft": True,
                               "msg": f"{it['name']} has avoided tag(s) {sorted(bad)}"})
        if total > self.request.budget:
            issues.append({"kind": "over_budget", "msg": f"Total Rs {total:,} exceeds budget Rs {self.request.budget:,} "
                                                         f"by Rs {total - self.request.budget:,}", "over": total - self.request.budget})
        hard = [i for i in issues if not i.get("soft")]
        leftover = max(0, self.request.budget - total)
        score = util + 0.4 * leftover / 1000.0
        return {"valid": not hard, "issues": issues, "total": total, "utility": round(score, 3),
                "leftover": leftover}

    def optimal(self) -> dict:
        """Exact optimum by depth-first branch-and-bound."""
        if self._optimal:
            return self._optimal
        needs = list(self.request.needs)
        options = []
        for cat in needs:
            opts = [(iid["id"], self.cost(iid["id"]), self.item_utility(iid["id"]))
                    for iid in self.candidates(cat, only_available=True)]
            opts.sort(key=lambda o: -o[2])
            options.append(opts)
        if any(not o for o in options):
            self._optimal = {"plan": None, "utility": 0.0, "total": 0, "feasible": False}
            return self._optimal
        min_rest = [0] * (len(needs) + 1)
        max_rest = [0.0] * (len(needs) + 1)
        for i in range(len(needs) - 1, -1, -1):
            min_rest[i] = min_rest[i + 1] + min(o[1] for o in options[i])
            max_rest[i] = max_rest[i + 1] + max(o[2] for o in options[i])
        budget = self.request.budget
        best = {"score": -1e9, "plan": None, "total": 0}

        def dfs(i, spent, util, chosen):
            if spent + min_rest[i] > budget:
                return
            if i == len(needs):
                score = util + 0.4 * (budget - spent) / 1000.0
                if score > best["score"]:
                    best.update(score=score, plan=dict(chosen), total=spent)
                return
            if util + max_rest[i] + 0.4 * budget / 1000.0 <= best["score"]:
                return
            for iid, c, u in options[i]:
                chosen[needs[i]] = iid
                dfs(i + 1, spent + c, util + u, chosen)
            chosen.pop(needs[i], None)

        dfs(0, 0, 0.0, {})
        self._optimal = {"plan": best["plan"], "utility": round(best["score"], 3), "total": best["total"],
                         "feasible": best["plan"] is not None}
        return self._optimal

    def score(self, plan: dict[str, str] | None) -> dict:
        """Correctness metrics vs the exact optimum."""
        opt = self.optimal()
        if not plan:
            return {"valid": False, "ratio": 0.0, "correct": False, "utility": 0.0, "total": 0, "issues": []}
        v = self.validate(plan)
        ratio = (v["utility"] / opt["utility"]) if (v["valid"] and opt["utility"] > 0) else 0.0
        return {"valid": v["valid"], "ratio": round(ratio, 4), "correct": v["valid"] and ratio >= 0.97,
                "utility": v["utility"], "total": v["total"], "issues": v["issues"]}

    # ------------------------------------------------------------------ serialisation
    def payload(self) -> dict:
        return {
            "task_id": self.task_id,
            "request": self.request.to_dict(),
            "time": self.world.now(),
            "candidates": {cat: self.candidates(cat) for cat in self.request.needs},
            "utility_of": {iid: self.item_utility(iid) for cat in self.request.needs
                           for iid in [c["id"] for c in self.candidates(cat)]},
        }

    def catalog_text(self) -> str:
        lines = []
        for cat in self.request.needs:
            lines.append(f"## {cat} ({CATEGORY_LABELS[cat]})")
            for c in self.candidates(cat):
                pp = " per person" if c["per_person"] else ""
                status = "OPEN" if c["shop_open"] else "CLOSED"
                stock = "in stock" if c["in_stock"] else "OUT OF STOCK"
                sale = f" (SALE from Rs {c['list_price']:,})" if c["price"] != c["list_price"] else ""
                lines.append(f"- [{c['id']}] {c['name']} | {c['shop_name']} (floor {c['floor']}) | "
                             f"Rs {c['price']:,}{pp}{sale} | tags: {', '.join(c['tags'])} | rating {c['quality']:.2f} | "
                             f"{status}, {stock}, crowd {c['crowd']:.2f}")
        return "\n".join(lines)

    def request_text(self) -> str:
        r = self.request
        brands = ", ".join(SHOP_INDEX[b]["name"] for b in r.fav_brands) or "none"
        return (f"Needs: {', '.join(r.needs)}\nBudget: Rs {r.budget:,}\nParty size: {r.party_size} "
                f"(dinner/dessert/movie are priced PER PERSON)\nLikes: {', '.join(r.like_tags) or 'none'}\n"
                f"Avoid: {', '.join(r.avoid_tags) or 'none'}\nFavourite brands: {brands}\n"
                f"Avoid crowds: {'yes' if r.avoid_crowds else 'no'}")
