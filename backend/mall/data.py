"""
Static knowledge about Emporium Mall, Johar Town, Lahore.

Facts drawn from public sources (Wikipedia "Emporium Mall", tourism/shopping guides):
  * Developed by Nishat Group, opened June 2016, Abdul Haque Road, Q-Block Johar Town.
  * ~2.7 million sq ft, 11 storeys, 200+ stores arranged along 5 levels of pedestrian walkways.
  * Store levels follow the official directory (nishatemporium.com/directory): Level 0 Sapphire,
    Samsung, Miniso...; Level 1 Nike, Adidas, Outfitters, J....; Level 2 Khaadi, food court,
    Universal Cinemas, Bounce; Level 3 (partial) Fun Factory, Bundu Khan.
  * Hyperstar (now Carrefour) hypermarket, Universal Cinemas (9-screen multiplex),
    a food court seating ~3,000 people on the third floor, Fun Factory and The Bounce,
    a 200-room five-star hotel above, ~2,000-car multi-level parking, solar back-up power.

Brand names are real tenants reported by public guides.  The exact unit position of each
shop is NOT published, so shop positions on each floor are an approximation for the
simulation.  Product names and prices are illustrative (realistic 2026 PKR ranges),
not real catalogue data.
"""

from __future__ import annotations

MALL_FACTS = {
    "name": "Emporium Mall",
    "city": "Lahore, Pakistan",
    "address": "Abdul Haque Road, Q-Block, Johar Town, Lahore",
    "developer": "Nishat Group",
    "opened": "June 2016",
    "floor_area_sqft": 2_700_000,
    "storeys": 11,
    "retail_levels": 5,
    "stores": "200+",
    "parking": "Multi-level parking for ~2,000 cars",
    "food_court_seats": 3000,
    "cinema": "Universal Cinemas - 9 screen multiplex",
    "hotel": "200-room five-star hotel (Nishat Hotel)",
    "power": "Grid + solar back-up",
    "hours": "Mon-Thu 10:00-22:30, Fri 10:00-23:00, Sat-Sun 10:00-23:30",
}

# --------------------------------------------------------------------------- geometry
FLOOR_HEIGHT = 7.0          # world units between floors
MINUTES_PER_UNIT = 0.035    # walking time per world unit (~2.5 m per unit, 1.2 m/s)

FLOORS = [   # official level naming (nishatemporium.com/directory): Level 0-3, Level 3 is a partial top level
    {"id": 0, "name": "Level 0 (Ground)", "theme": "Carrefour, home & lifestyle"},
    {"id": 1, "name": "Level 1", "theme": "Sports, denim, J. & Outfitters"},
    {"id": 2, "name": "Level 2", "theme": "Khaadi, food court, Universal Cinemas & Bounce"},
    {"id": 3, "name": "Level 3", "theme": "Fun Factory & Bundu Khan"},
]

SLOT_X = [-54, -36, -18, 0, 18, 36, 54]   # shop unit centres along each row
ROW_Z = {"N": 10.0, "S": -10.0}            # corridor centre line in front of each row
ANCHOR_X = {"W": -76.0, "E": 76.0}

# shop: id, name, category, floor, side (N/S/W/E), slot index (None for anchors),
#       brand colour, sign colour, hours
SHOPS = [   # level per the official directory; unit position within a level is approximate
    # ---------------- Level 0
    ("carrefour", "Carrefour (Hyperstar)", "hypermarket", 0, "W", None, "#1e5aa8", "#ffffff"),
    ("sapphire", "Sapphire", "fashion", 0, "N", 0, "#0d0d0d", "#ffffff"),
    ("nishat_linen", "Nishat Linen", "home", 0, "N", 1, "#3a3a3a", "#f0e6d2"),
    ("alkaram", "Alkaram Studio", "fashion", 0, "N", 2, "#111111", "#e6c36a"),
    ("gul_ahmed", "Ideas by Gul Ahmed", "fashion", 0, "N", 3, "#5b1a32", "#ffffff"),
    ("samsung", "Samsung", "electronics", 0, "N", 4, "#1428a0", "#ffffff"),
    ("miniso", "Miniso", "lifestyle", 0, "N", 5, "#e60012", "#ffffff"),
    ("j_fragrances", "J. Fragrances", "fragrance", 0, "N", 6, "#2a1f14", "#e0c38c"),
    ("bonanza", "Bonanza Satrangi", "fashion", 0, "S", 0, "#e8457a", "#ffffff"),
    ("bata", "Bata", "footwear", 0, "S", 1, "#e2001a", "#ffffff"),
    ("gloria_jeans", "Gloria Jean's Coffees", "cafe", 0, "S", 2, "#5a2d0c", "#f3e2c7"),
    ("sana_safinaz", "Sana Safinaz", "fashion", 0, "S", 4, "#f4efe8", "#222222"),
    ("generation", "Generation", "fashion", 0, "S", 5, "#b8323a", "#ffffff"),
    ("hush_puppies", "Hush Puppies", "footwear", 0, "S", 6, "#8a5a2b", "#ffffff"),
    ("watches_intl", "Watches International", "accessories", 0, "S", 3, "#20201f", "#d4af37"),
    # ---------------- Level 1
    ("nike", "Nike", "sportswear", 1, "N", 0, "#111111", "#ffffff"),
    ("adidas", "Adidas", "sportswear", 1, "N", 1, "#000000", "#ffffff"),
    ("skechers", "Skechers", "footwear", 1, "N", 2, "#0b3d91", "#ffffff"),
    ("outfitters", "Outfitters", "fashion", 1, "N", 3, "#1c1c1c", "#ffffff"),
    ("breakout", "Breakout", "fashion", 1, "N", 4, "#000000", "#ffde00"),
    ("charcoal", "Charcoal", "fashion", 1, "N", 5, "#2e2e2e", "#ffffff"),
    ("limelight", "Limelight", "fashion", 1, "N", 6, "#7fbf3f", "#ffffff"),
    ("junaid_jamshed", "J. (Junaid Jamshed)", "fashion", 1, "S", 0, "#1a1a1a", "#c9a14a"),
    ("levis", "Levi's", "denim", 1, "S", 1, "#c41230", "#ffffff"),
    ("cambridge", "Cambridge", "fashion", 1, "S", 2, "#0f2a4a", "#ffffff"),
    ("stylo", "Stylo", "footwear", 1, "S", 3, "#d6006e", "#ffffff"),
    ("second_cup", "Second Cup", "cafe", 1, "S", 4, "#6b1e1e", "#ffffff"),
    ("uniworth", "Uniworth", "fashion", 1, "S", 5, "#123a6b", "#ffffff"),
    ("sapphire_home", "Sapphire Home", "home", 1, "S", 6, "#efe9df", "#222222"),
    # ---------------- Level 2 (Khaadi, food court, cinema, Bounce)
    ("universal_cinemas", "Universal Cinemas", "cinema", 2, "W", None, "#7a0019", "#ffd700"),
    ("bounce", "Bounce", "entertainment", 2, "E", None, "#00a6d6", "#ffffff"),
    ("khaadi", "Khaadi", "fashion", 2, "N", 0, "#2b2b2b", "#f2d27a"),
    ("mcdonalds", "McDonald's", "food", 2, "N", 1, "#da291c", "#ffc72c"),
    ("kfc", "KFC", "food", 2, "N", 2, "#a3080c", "#ffffff"),
    ("pizza_hut", "Pizza Hut", "food", 2, "N", 3, "#ee3124", "#ffffff"),
    ("optp", "OPTP", "food", 2, "N", 4, "#f15a22", "#ffffff"),
    ("ranchers", "Ranchers", "food", 2, "N", 5, "#231f20", "#f7b500"),
    ("johnny_jugnu", "Johnny & Jugnu", "food", 2, "N", 6, "#ffd200", "#1b1b1b"),
    ("mothercare", "Mothercare", "kids", 2, "S", 0, "#003e7e", "#ffffff"),
    ("toy_world", "Carrefour Toys & Kids", "kids", 2, "S", 1, "#ffb400", "#1e1e1e"),
    ("gelato_affair", "Gelato Affair", "dessert", 2, "S", 2, "#f7c6d9", "#5a1a32"),
    ("food_court", "Food Court (3,000 seats)", "food_court", 2, "S", 3, "#c58b3a", "#ffffff"),
    ("book_corner", "Book & Gift Corner", "books", 2, "S", 4, "#2f5d50", "#ffffff"),
    ("eye_wear", "Vision Express", "eyewear", 2, "S", 5, "#00539f", "#ffffff"),
    ("apple_mercantile", "Apple Store by Mercantile", "electronics", 2, "S", 6, "#e5e5e5", "#111111"),
    # ---------------- Level 3 (partial top level)
    ("fun_factory", "Fun Factory", "entertainment", 3, "W", None, "#ff8a00", "#ffffff"),
    ("bundu_khan", "Bundu Khan", "food", 3, "N", 1, "#0e5c2f", "#ffe9a8"),
]

# Tenants confirmed by public sources (the rest are representative of the mall's tenant mix).
VERIFIED_TENANTS = {
    "carrefour", "khaadi", "sapphire", "junaid_jamshed", "gul_ahmed", "sana_safinaz", "limelight",
    "generation", "gloria_jeans", "bonanza", "alkaram", "uniworth", "hush_puppies", "miniso",
    "watches_intl", "nike", "adidas", "skechers", "levis", "second_cup", "samsung", "gelato_affair",
    "fun_factory", "bounce", "universal_cinemas", "mcdonalds", "kfc", "pizza_hut", "optp",
    "ranchers", "bundu_khan", "johnny_jugnu", "food_court",
}


def _build_shops():
    shops = {}
    for sid, name, cat, floor, side, slot, color, sign in SHOPS:
        if side in ("N", "S"):
            x = SLOT_X[slot]
            door = (x, ROW_Z[side])
            node = f"F{floor}_{side}{slot}"
            box = {"x": x, "z": (24.0 if side == "N" else -24.0), "w": 16.0, "d": 20.0}
        else:
            x = ANCHOR_X[side]
            door = (x - 6 if side == "E" else x + 6, 0.0)
            node = f"F{floor}_{side}A"
            box = {"x": x + (8 if side == "E" else -8), "z": 0.0, "w": 28.0, "d": 60.0}
        late = cat in ("food", "cinema", "food_court", "dessert", "entertainment")
        shops[sid] = {
            "id": sid, "name": name, "category": cat, "floor": floor, "side": side,
            "slot": slot, "color": color, "sign": sign, "door": door, "node": node, "box": box,
            "open": 10 * 60, "close": (23 * 60 + 30) if late else (23 * 60),
            "verified": sid in VERIFIED_TENANTS,
        }
    return shops


SHOP_INDEX = _build_shops()

ENTRANCE = {"id": "entrance", "name": "Main Entrance (Abdul Haque Road)", "node": "F0_EA", "floor": 0}

# --------------------------------------------------------------------------- catalogue
# item: id, shop, category, name, price (PKR), tags, quality (0-1), stock
CATALOG_RAW = [
    # Women's Eid outfits
    ("kh_lawn3", "khaadi", "women_outfit", "Khaadi Embroidered Lawn 3-Piece", 9800, ["pastel", "embroidered", "traditional"], 0.86, 6),
    ("kh_silk", "khaadi", "women_outfit", "Khaadi Raw Silk Festive Suit", 16500, ["festive", "embroidered", "red"], 0.93, 3),
    ("sa_chiffon", "sapphire", "women_outfit", "Sapphire Chiffon Eid Collection", 14900, ["pastel", "festive", "embroidered"], 0.92, 4),
    ("sa_cambric", "sapphire", "women_outfit", "Sapphire Printed Cambric 2-Piece", 7200, ["printed", "blue", "casual"], 0.74, 9),
    ("ga_jacquard", "gul_ahmed", "women_outfit", "Gul Ahmed Jacquard 3-Piece", 8900, ["traditional", "green", "embroidered"], 0.80, 7),
    ("ss_luxury", "sana_safinaz", "women_outfit", "Sana Safinaz Luxury Pret", 21500, ["luxury", "festive", "pastel"], 0.97, 2),
    ("ll_pret", "limelight", "women_outfit", "Limelight Embroidered Pret Kurta", 5900, ["pastel", "casual", "embroidered"], 0.70, 10),
    ("bz_lawn", "bonanza", "women_outfit", "Bonanza Satrangi Eid Lawn", 6900, ["printed", "blue", "traditional"], 0.72, 8),
    ("ak_formal", "alkaram", "women_outfit", "Alkaram Studio Formal 3-Piece", 11800, ["festive", "black", "embroidered"], 0.84, 5),
    ("gn_kurta", "generation", "women_outfit", "Generation Block-Print Kurta", 6400, ["printed", "traditional", "red"], 0.73, 6),
    # Men's kurta
    ("jj_kurta", "junaid_jamshed", "men_kurta", "J. Cotton Kurta Shalwar", 7900, ["traditional", "white"], 0.85, 8),
    ("jj_wash", "junaid_jamshed", "men_kurta", "J. Wash & Wear Premium Suit", 11500, ["traditional", "formal", "blue"], 0.90, 4),
    ("ga_men", "gul_ahmed", "men_kurta", "Ideas Man Embroidered Kurta", 6900, ["embroidered", "black"], 0.78, 6),
    ("uw_kurta", "uniworth", "men_kurta", "Uniworth Festive Kurta", 8500, ["formal", "white"], 0.82, 5),
    ("ak_men", "alkaram", "men_kurta", "Alkaram Men's Shalwar Kameez", 9800, ["traditional", "green"], 0.81, 5),
    ("cb_kurta", "cambridge", "men_kurta", "Cambridge Classic Kurta", 6200, ["casual", "blue"], 0.72, 7),
    # Shoes
    ("hp_loafer", "hush_puppies", "shoes", "Hush Puppies Leather Loafers", 14500, ["formal", "leather", "brown"], 0.90, 3),
    ("hp_sandal", "hush_puppies", "shoes", "Hush Puppies Comfort Sandals", 8900, ["casual", "leather"], 0.80, 5),
    ("jj_peshawari", "junaid_jamshed", "shoes", "J. Peshawari Chappal", 6500, ["traditional", "leather"], 0.83, 6),
    ("nk_air", "nike", "shoes", "Nike Air Zoom Pegasus", 32000, ["sporty", "white"], 0.95, 4),
    ("ad_ultra", "adidas", "shoes", "Adidas Ultraboost Light", 29500, ["sporty", "black"], 0.94, 3),
    ("sk_walk", "skechers", "shoes", "Skechers GOwalk Max", 13900, ["sporty", "casual"], 0.84, 6),
    ("st_khussa", "stylo", "shoes", "Stylo Embellished Khussa", 4200, ["traditional", "festive"], 0.70, 9),
    ("bt_formal", "bata", "shoes", "Bata Comfit Formal Shoes", 7400, ["formal", "black", "leather"], 0.76, 7),
    # Gifts
    ("mn_set", "miniso", "gift", "Miniso Fragrance & Skincare Gift Set", 3900, ["gift", "pastel"], 0.66, 12),
    ("sm_buds", "samsung", "gift", "Samsung Galaxy Buds FE", 21999, ["tech"], 0.88, 5),
    ("jf_attar", "j_fragrances", "gift", "J. Janan Attar Gift Box", 5500, ["gift", "traditional", "fragrance"], 0.84, 8),
    ("sh_shawl", "sapphire_home", "gift", "Sapphire Home Pashmina Shawl", 8800, ["gift", "pastel", "traditional"], 0.88, 4),
    ("nl_bedset", "nishat_linen", "gift", "Nishat Linen Embroidered Bed Set", 12500, ["home", "embroidered"], 0.86, 3),
    ("wi_watch", "watches_intl", "gift", "Classic Ladies Wrist Watch", 18500, ["luxury"], 0.90, 2),
    ("cf_hamper", "carrefour", "gift", "Carrefour Eid Mithai & Dry-Fruit Hamper", 4800, ["gift", "food", "traditional"], 0.78, 15),
    ("bk_quran", "book_corner", "gift", "Illuminated Quran Gift Edition", 6200, ["gift", "traditional"], 0.85, 4),
    # Kids
    ("ty_lego", "toy_world", "kids_toy", "Building Blocks Mega Set", 8900, ["kids", "educational"], 0.88, 4),
    ("ty_car", "toy_world", "kids_toy", "Remote Control Racing Car", 5600, ["kids", "fun"], 0.78, 6),
    ("mc_plush", "mothercare", "kids_toy", "Mothercare Plush Teddy", 3400, ["kids", "soft"], 0.72, 10),
    ("mn_plush", "miniso", "kids_toy", "Miniso We Bare Bears Plush", 2600, ["kids", "fun"], 0.68, 14),
    ("ff_card", "fun_factory", "kids_toy", "Fun Factory Play Card (Rs 5,000 load)", 5000, ["kids", "fun", "experience"], 0.83, 99),
    ("bn_pass", "bounce", "kids_toy", "The Bounce 1-Hour Jump Pass", 3500, ["kids", "fun", "experience", "sporty"], 0.80, 99),
    # Dinner (per person)
    ("bk_dinner", "bundu_khan", "dinner", "Bundu Khan BBQ Platter (per person)", 1900, ["desi", "bbq", "traditional"], 0.88, 999),
    ("kfc_meal", "kfc", "dinner", "KFC Mighty Zinger Meal (per person)", 1250, ["fastfood"], 0.72, 999),
    ("mcd_meal", "mcdonalds", "dinner", "McDonald's Big Mac Meal (per person)", 1350, ["fastfood"], 0.70, 999),
    ("ph_pizza", "pizza_hut", "dinner", "Pizza Hut Family Pizza share (per person)", 1500, ["fastfood", "italian"], 0.74, 999),
    ("optp_meal", "optp", "dinner", "OPTP Burger & Fries (per person)", 1100, ["fastfood"], 0.69, 999),
    ("rn_burger", "ranchers", "dinner", "Ranchers Smash Burger (per person)", 1650, ["fastfood", "gourmet"], 0.82, 999),
    ("jj_burger", "johnny_jugnu", "dinner", "Johnny & Jugnu Wehshi Burger (per person)", 1450, ["fastfood", "desi"], 0.80, 999),
    # Dessert (per person)
    ("ga_gelato", "gelato_affair", "dessert", "Gelato Affair Double Scoop (per person)", 950, ["dessert", "sweet"], 0.85, 999),
    ("gj_coffee", "gloria_jeans", "dessert", "Gloria Jean's Mocha + Brownie (per person)", 1200, ["coffee", "sweet"], 0.78, 999),
    ("sc_latte", "second_cup", "dessert", "Second Cup Latte + Cake (per person)", 1150, ["coffee", "sweet"], 0.76, 999),
    # Movie (per person)
    ("uc_standard", "universal_cinemas", "movie", "Universal Cinemas Standard Seat (per person)", 1300, ["movie"], 0.75, 120),
    ("uc_gold", "universal_cinemas", "movie", "Universal Cinemas Gold Class Recliner (per person)", 2800, ["movie", "luxury"], 0.92, 24),
]

PER_PERSON_CATEGORIES = {"dinner", "dessert", "movie"}

CATEGORY_LABELS = {
    "women_outfit": "Women's Eid outfit",
    "men_kurta": "Men's kurta",
    "shoes": "Shoes",
    "gift": "Gift (e.g. for Ammi)",
    "kids_toy": "Kids toy / activity",
    "dinner": "Dinner",
    "dessert": "Dessert / coffee",
    "movie": "Movie tickets",
}
ALL_CATEGORIES = list(CATEGORY_LABELS)

MOVIE_SHOWTIMES = ["19:15", "20:30", "21:30", "22:15"]


def _build_catalog():
    cat = {}
    for iid, shop, category, name, price, tags, quality, stock in CATALOG_RAW:
        cat[iid] = {
            "id": iid, "shop": shop, "category": category, "name": name, "price": price,
            "tags": tags, "quality": quality, "stock": stock,
            "per_person": category in PER_PERSON_CATEGORIES,
            "shop_name": SHOP_INDEX[shop]["name"], "floor": SHOP_INDEX[shop]["floor"],
        }
    return cat


CATALOG = _build_catalog()


def items_by_category(category: str):
    return [it for it in CATALOG.values() if it["category"] == category]
