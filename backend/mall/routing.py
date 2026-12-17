"""Walkway graph of the mall and crowd/outage-aware shortest paths (Dijkstra)."""

from __future__ import annotations

import heapq
import math

from .data import FLOORS, FLOOR_HEIGHT, MINUTES_PER_UNIT, ROW_Z, SLOT_X, SHOP_INDEX

ESCALATOR_RIDE_MIN = 0.9
LIFT_BASE_WAIT_MIN = 1.4


def _build_graph():
    nodes: dict[str, tuple[float, float, int]] = {}
    edges: dict[str, list[tuple[str, str]]] = {}   # node -> [(neighbour, edge_type)]

    def add_node(nid, x, z, f):
        nodes[nid] = (x, z, f)
        edges.setdefault(nid, [])

    def link(a, b, kind="walk"):
        edges[a].append((b, kind))
        edges[b].append((a, kind))

    for fl in FLOORS:
        f = fl["id"]
        for side in ("N", "S"):
            z = ROW_Z[side]
            add_node(f"F{f}_{side}W", -66.0, z, f)
            for i, x in enumerate(SLOT_X):
                add_node(f"F{f}_{side}{i}", float(x), z, f)
            add_node(f"F{f}_{side}E", 66.0, z, f)
            chain = [f"F{f}_{side}W"] + [f"F{f}_{side}{i}" for i in range(len(SLOT_X))] + [f"F{f}_{side}E"]
            for a, b in zip(chain, chain[1:]):
                link(a, b)
        add_node(f"F{f}_WB", -66.0, 0.0, f)   # west bridge (escalator E1)
        add_node(f"F{f}_EB", 66.0, 0.0, f)    # east bridge (escalator E2)
        add_node(f"F{f}_CB", 0.0, 0.0, f)     # centre bridge (glass lift L1)
        add_node(f"F{f}_WA", -70.0, 0.0, f)   # west anchor door
        add_node(f"F{f}_EA", 70.0, 0.0, f)    # east anchor door / main entrance on G
        for side in ("N", "S"):
            link(f"F{f}_{side}W", f"F{f}_WB")
            link(f"F{f}_{side}E", f"F{f}_EB")
            link(f"F{f}_{side}3", f"F{f}_CB")
        link(f"F{f}_WB", f"F{f}_WA")
        link(f"F{f}_EB", f"F{f}_EA")

    for f in range(len(FLOORS) - 1):
        link(f"F{f}_WB", f"F{f+1}_WB", "E1")
        link(f"F{f}_EB", f"F{f+1}_EB", "E2")
    for f in range(len(FLOORS)):
        for g in range(f + 1, len(FLOORS)):
            link(f"F{f}_CB", f"F{g}_CB", "L1")
    return nodes, edges


NODES, EDGES = _build_graph()


def node_pos3d(nid: str):
    x, z, f = NODES[nid]
    return [x, f * FLOOR_HEIGHT, z]


def edge_cost(a: str, b: str, kind: str, world) -> float | None:
    """Minutes to traverse edge a->b given live world state. None = blocked."""
    xa, za, fa = NODES[a]
    xb, zb, fb = NODES[b]
    if kind == "walk":
        crowd = world.crowd.get(f"F{fa}", 0.3) if world else 0.3
        return math.hypot(xa - xb, za - zb) * MINUTES_PER_UNIT * (1.0 + 0.9 * crowd)
    if kind in ("E1", "E2"):
        if world and not world.escalators.get(kind, True):
            return None
        return ESCALATOR_RIDE_MIN
    if kind == "L1":
        wait = LIFT_BASE_WAIT_MIN
        if world:
            wait += world.lift_queue_min
        return wait + 0.25 * abs(fa - fb)
    return None


def shortest_path(start: str, goal: str, world=None, avoid: set[str] | None = None):
    """Dijkstra.  Returns (minutes, [node ids], [edge kinds]) or (inf, [], [])."""
    avoid = avoid or set()
    dist = {start: 0.0}
    prev: dict[str, tuple[str, str]] = {}
    pq = [(0.0, start)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == goal:
            break
        if d > dist.get(u, math.inf):
            continue
        for v, kind in EDGES[u]:
            if kind in avoid:
                continue
            c = edge_cost(u, v, kind, world)
            if c is None:
                continue
            nd = d + c
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = (u, kind)
                heapq.heappush(pq, (nd, v))
    if goal not in dist:
        return math.inf, [], []
    path, kinds = [goal], []
    while path[-1] != start:
        u, kind = prev[path[-1]]
        kinds.append(kind)
        path.append(u)
    path.reverse()
    kinds.reverse()
    return dist[goal], path, kinds


def shop_node(shop_or_place: str) -> str:
    if shop_or_place == "entrance":
        return "F0_EA"
    return SHOP_INDEX[shop_or_place]["node"]


def route_through(stops: list[str], world=None, start: str = "entrance", avoid: set[str] | None = None):
    """Route visiting `stops` (shop ids) in order. Returns dict with legs, total minutes, waypoints."""
    legs, total, cur = [], 0.0, shop_node(start)
    for s in stops:
        tgt = shop_node(s)
        minutes, path, kinds = shortest_path(cur, tgt, world, avoid)
        legs.append({"to": s, "minutes": round(minutes, 2), "path": path, "kinds": kinds,
                     "waypoints": [node_pos3d(n) for n in path]})
        total += minutes
        cur = tgt
    return {"stops": stops, "total_minutes": round(total, 2), "legs": legs,
            "uses": sorted({k for leg in legs for k in leg["kinds"] if k != "walk"})}
