"""Routes across all of Lumberland: the ground router outside the cave (lt2nav/worldnav.py: roads, open ground, the
toll bridge, dynamite gates, the ferry), joined up with the maze router for destinations inside the cave."""
import numpy as np

# ------------------------------------------------------------------------------------------------ maze + world
MAZE_BOX = (2900.0, 5460.0, -60.0, 1300.0)     # the maze router's area (x0, x1, z0, z1)
CAVE_Y = -30.0                                  # below this, inside that box, is the cave


def in_cave(p):
    x0, x1, z0, z1 = MAZE_BOX
    return x0 <= p[0] <= x1 and z0 <= p[2] <= z1 and p[1] < CAVE_Y


def _shift(info, k):
    """A world route's info with its route indices moved on by k (the route has k points in front of it)."""
    out = dict(info)
    out["events"] = [dict(e, i=e["i"] + k) for e in info["events"]]
    out["ferry"] = None if info["ferry"] is None else (info["ferry"][0] + k, info["ferry"][1] + k)
    out["tags"] = np.concatenate([np.zeros(k, np.uint8), info["tags"]])
    return out


class Planner:
    """route(pos, door, dest) like the maze Router's, for any start and destination on the map. After each route,
    self.info describes it: {"tags": per point (worldnav.ROAD, LIFT, FERRY, GATE; zeros in the cave), "events":
    [{"i", "kind", "text"}] (toll, gate, drop, rockbridge, walk), "ferry": (i0, i1) or None, "world": (i0, i1) the
    part outside the cave}."""

    def __init__(self, maze_router, nav, destinations, entrance):
        self.maze = maze_router
        self.nav = nav
        self.dests = destinations
        self.entrance = np.asarray(entrance, float)
        self.info = None
        self.targets = maze_router.targets

    @property
    def ferry_at(self):
        return None if self.info is None else self.info["ferry"]

    def _world(self, a, b):
        r = self.nav.route(a, b)
        if r is None:
            return None, None
        return r["poly"], {"tags": r["tags"], "events": r["events"], "ferry": r["ferry"], "walk": r.get("walk", 0.0)}

    def route(self, pos, door, dest, max_len=None):
        pos = np.asarray(pos, float)
        d = self.dests.get(dest)
        self.info = None
        if d is None:
            return None
        goal = np.asarray(d["pos"], float)
        a_cave, b_cave = in_cave(pos), in_cave(goal)
        none = lambda n: {"tags": np.zeros(n, np.uint8), "events": [], "ferry": None, "walk": 0.0, "world": (0, 0)}
        if a_cave and b_cave:
            r = self.maze.route(pos, door, dest, max_len=max_len)
            if r is not None:
                self.info = none(len(r))
            return r
        if a_cave:
            r1 = self.maze.route(pos, door, "entrance", max_len=max_len)
            if r1 is None:
                return None
            r2, info = self._world(self.entrance, goal)
            if r2 is None:
                return None
            self.info = _shift(info, len(r1) - 1)
            self.info["world"] = (len(r1) - 1, len(r1) - 1 + len(r2))
            return np.vstack([r1, r2[1:]])
        if b_cave:
            r1, info = self._world(pos, self.entrance)
            r2 = self.maze.route(self.entrance, door, dest)
            if r1 is None or r2 is None:
                return None
            info["tags"] = np.concatenate([info["tags"], np.zeros(len(r2) - 1, np.uint8)])
            info["world"] = (0, len(r1))
            self.info = info
            return np.vstack([r1, r2[1:]])
        r, info = self._world(pos, goal)
        if r is None:
            return None
        info["world"] = (0, len(r))
        self.info = info
        return r
