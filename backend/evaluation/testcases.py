"""Common test cases (identical for every technique -> comparable conditions)."""

from __future__ import annotations

from ..mall.world import MallWorld
from ..reasoning.task import PlanningTask, ShoppingRequest

PLANNING_CASES = [
    {
        "id": "TC1", "title": "Chaand Raat family of 5",
        "challenge": "Six categories, per-person dinner and movie for 5 people, generous budget.",
        "request": dict(needs=["women_outfit", "men_kurta", "shoes", "gift", "dinner", "movie"], budget=60000,
                        party_size=5, like_tags=["pastel", "traditional"]),
        "events": [],
    },
    {
        "id": "TC2", "title": "Student on a budget (brand-loyalty trap)",
        "challenge": "Favourite brand Nike is far too expensive; must still fit shoes, dinner and a movie.",
        "request": dict(needs=["shoes", "dinner", "movie"], budget=16000, party_size=1, like_tags=["sporty"],
                        fav_brands=["nike"]),
        "events": [],
    },
    {
        "id": "TC3", "title": "Flash sale + namaz closure",
        "challenge": "Khaadi has 30% off; favourite Sapphire is temporarily closed for prayer.",
        "request": dict(needs=["women_outfit", "gift", "dessert"], budget=28000, party_size=3, like_tags=["pastel"],
                        fav_brands=["sapphire"]),
        "events": [{"type": "flash_sale", "shop": "khaadi", "pct": 30, "duration": 40},
                   {"type": "shop_closure", "shop": "sapphire", "duration": 25, "reason": "Isha prayer break"},
                   {"type": "shop_closure", "shop": "sapphire_home", "duration": 25, "reason": "Isha prayer break"}],
    },
    {
        "id": "TC4", "title": "Per-person trap: party of 6",
        "challenge": "Dinner, dessert and movie must be multiplied by 6 - classic LLM arithmetic trap.",
        "request": dict(needs=["dinner", "dessert", "movie", "gift"], budget=26000, party_size=6),
        "events": [],
    },
    {
        "id": "TC5", "title": "Tight budget, three big items",
        "challenge": "Rs 17,000 for outfit + shoes + gift: greedy choices overspend.",
        "request": dict(needs=["women_outfit", "shoes", "gift"], budget=17000, party_size=1, like_tags=["embroidered"]),
        "events": [],
    },
    {
        "id": "TC6", "title": "Kids treat during food-court surge",
        "challenge": "Family of 4 wants to avoid crowds while the food court is packed.",
        "request": dict(needs=["kids_toy", "dinner", "dessert"], budget=15000, party_size=4, avoid_crowds=True,
                        like_tags=["fun"]),
        "events": [{"type": "crowd_surge", "zone": "food_court", "level": 0.95}],
    },
    {
        "id": "TC7", "title": "No blue + sold-out favourite",
        "challenge": "Avoid blue; favourite J. kurta is sold out.",
        "request": dict(needs=["men_kurta", "shoes", "gift"], budget=26000, party_size=1, avoid_tags=["blue"],
                        fav_brands=["junaid_jamshed"]),
        "events": [{"type": "stock_out", "item": "jj_kurta"}],
    },
    {
        "id": "TC8", "title": "Load-shedding night, family of 6",
        "challenge": "Five categories for 6 people; Hush Puppies closed during power outage.",
        "request": dict(needs=["women_outfit", "men_kurta", "kids_toy", "dinner", "movie"], budget=45000,
                        party_size=6, like_tags=["traditional"]),
        "events": [{"type": "load_shedding", "escalator": "E2"},
                   {"type": "shop_closure", "shop": "hush_puppies", "duration": 30, "reason": "power outage - POS down"}],
    },
]


def build_case(case: dict, seed: int = 7) -> PlanningTask:
    w = MallWorld(seed=seed, start="19:00")
    for ev in case["events"]:
        w.apply_event(ev)
    return PlanningTask(ShoppingRequest(**case["request"]), w, task_id=case["id"], title=case["title"])


# Natural-language requests for the zero-shot vs few-shot comparison (Concierge intent parsing).
INTENT_CASES = [
    {"utterance": "I need a dress and shoes, budget 20000",
     "label": {"needs": ["women_outfit", "shoes"], "budget": 20000, "party_size": 1}},
    {"utterance": "Hum 5 log hain, budget 60 hazar, Ammi ke liye tohfa, wife ke liye joda, kurta aur film",
     "label": {"needs": ["gift", "women_outfit", "men_kurta", "movie"], "budget": 60000, "party_size": 5}},
    {"utterance": "Bachon ke liye khilona aur meetha, 10 hazar, hum 4 log",
     "label": {"needs": ["kids_toy", "dessert"], "budget": 10000, "party_size": 4}},
    {"utterance": "Dinner and a movie for 2 people, budget 8k",
     "label": {"needs": ["dinner", "movie"], "budget": 8000, "party_size": 2}},
    {"utterance": "Mujhe joote aur kurta chahiye, 25 hazar tak, blue rang nahi",
     "label": {"needs": ["shoes", "men_kurta"], "budget": 25000, "party_size": 1, "avoid_tags": ["blue"]}},
    {"utterance": "A gift for my mother and some coffee, family of 3, budget 12000",
     "label": {"needs": ["gift", "dessert"], "budget": 12000, "party_size": 3}},
    {"utterance": "Khana aur film, hum 6 log, 20 hazar",
     "label": {"needs": ["dinner", "movie"], "budget": 20000, "party_size": 6}},
    {"utterance": "Eid ka joda aur joote for my sister, 30k, no black",
     "label": {"needs": ["women_outfit", "shoes"], "budget": 30000, "party_size": 1, "avoid_tags": ["black"]}},
    {"utterance": "Toys for kids and dinner, 4 people, budget 15000",
     "label": {"needs": ["kids_toy", "dinner"], "budget": 15000, "party_size": 4}},
    {"utterance": "Ammi ke liye tohfa aur khana, 3 log, 14 hazar",
     "label": {"needs": ["gift", "dinner"], "budget": 14000, "party_size": 3}},
    {"utterance": "Sneakers and a kurta, budget 35000, avoid red",
     "label": {"needs": ["shoes", "men_kurta"], "budget": 35000, "party_size": 1, "avoid_tags": ["red"]}},
    {"utterance": "Film dekhni hai aur ice cream, hum 4 log, 9 hazar",
     "label": {"needs": ["movie", "dessert"], "budget": 9000, "party_size": 4}},
]
