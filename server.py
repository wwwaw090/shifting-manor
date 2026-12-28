#!/usr/bin/env python3
"""
The Shifting Manor — multiplayer co-op puzzle roguelite (Blue Prince inspired).
Portable WSGI server (Python stdlib only, zero dependencies).

Core mechanic (Blue Prince drafting):
  - The manor is built dynamically. You start in an entrance hall.
  - When you move through a door into unexplored space, you are offered
    THREE room blueprints to choose from. You pick one and it is placed.
  - Room types: hall, key, puzzle (rune), plate, and the Prince's Chamber.
  - Co-op: pressure plates need 2 players; anyone can solve the rune lock.
  - Goal: explore, choose wisely, and reach the Prince's Chamber together.

Runs locally:      python server.py
Deploys anywhere:  any WSGI host (PythonAnywhere, Render, Glitch, Fly, etc.)
"""

import json
import os
import random
import re
import threading
import time
from urllib.parse import urlparse, parse_qs
from wsgiref.simple_server import make_server

PORT = int(os.environ.get("PORT", "8000"))
HERE = os.path.dirname(os.path.abspath(__file__))

# Grid bounds for the manor
GRID_MIN = -6
GRID_MAX = 6

# Room blueprint types
KIND_HALL = "hall"
KIND_KEY = "key"
KIND_PUZZLE = "puzzle"
KIND_PLATE = "plate"
KIND_CHAMBER = "chamber"

DIRS = {"N": (0, -1), "S": (0, 1), "E": (1, 0), "W": (-1, 0)}
OPP = {"N": "S", "S": "N", "E": "W", "W": "E"}


def cell_key(x, y):
    return f"{x},{y}"


def in_bounds(x, y):
    return GRID_MIN <= x <= GRID_MAX and GRID_MIN <= y <= GRID_MAX


# --------------------------------------------------------------------------
# Room blueprints & placement
# --------------------------------------------------------------------------

def new_room(x, y, kind):
    return {
        "id": cell_key(x, y), "x": x, "y": y, "kind": kind,
        "doors": {"N": None, "S": None, "E": None, "W": None},
        "solved": False, "puzzle": None, "plates": 0, "plate_target": None,
    }


def make_blueprint(kind, rng):
    """Create a room blueprint (contents) of the given kind."""
    room = {
        "kind": kind, "solved": False, "puzzle": None,
        "plates": 0, "plate_target": None,
    }
    if kind == KIND_PUZZLE:
        room["puzzle"] = {
            "type": "rune",
            "target": [rng.randrange(4) for _ in range(3)],
            "guess": [None, None, None],
        }
    elif kind == KIND_PLATE:
        room["plates"] = 2
    return room


def generate_choices(placed_count, rng):
    """Return 3 distinct room blueprints to choose from.

    The Chamber becomes available as exploration deepens, and is guaranteed
    once enough rooms have been placed — so the manor is always winnable.
    """
    pool = [KIND_HALL, KIND_HALL, KIND_KEY, KIND_PUZZLE, KIND_PLATE]
    # chamber availability grows with exploration
    chamber_chance = min(0.6, 0.1 + placed_count * 0.08)
    chamber_available = rng.random() < chamber_chance or placed_count >= 6

    if chamber_available:
        pool = [KIND_HALL, KIND_KEY, KIND_PUZZLE, KIND_PLATE, KIND_CHAMBER]

    rng.shuffle(pool)
    # pick 3 distinct, but bias toward useful rooms
    choices = []
    seen = set()
    for k in pool:
        if k not in seen:
            choices.append(make_blueprint(k, rng))
            seen.add(k)
        if len(choices) == 3:
            break
    # backfill if needed
    while len(choices) < 3:
        k = rng.choice(pool)
        choices.append(make_blueprint(k, rng))
    return choices


def place_room(game, x, y, blueprint, from_dir):
    """Place a room at (x,y), entered from direction `from_dir`.

    Connects the door back to the previous room and adds 1-2 random extra
    doors to unexplored neighbours, creating a branching manor.
    """
    room = new_room(x, y, blueprint["kind"])
    room["solved"] = blueprint.get("solved", False)
    room["puzzle"] = blueprint.get("puzzle")
    room["plates"] = blueprint.get("plates", 0)

    # connect back to previous room
    px, py = x - DIRS[from_dir][0], y - DIRS[from_dir][1]
    room["doors"][OPP[from_dir]] = cell_key(px, py)
    prev = game.rooms.get(cell_key(px, py))
    if prev:
        prev["doors"][from_dir] = cell_key(x, y)

    # add 1-2 extra doors to random empty neighbours
    extra = rng_choice(1, 2)
    dirs = [d for d in DIRS if d != OPP[from_dir]]
    rng_shuffle(dirs)
    for d in dirs[:extra]:
        nx, ny = x + DIRS[d][0], y + DIRS[d][1]
        if in_bounds(nx, ny) and cell_key(nx, ny) not in game.rooms:
            room["doors"][d] = cell_key(nx, ny)

    game.rooms[cell_key(x, y)] = room

    # if this is the chamber, mark it and wire the plate gate if a plate room exists
    if room["kind"] == KIND_CHAMBER:
        game.chamber_id = cell_key(x, y)
        # find a plate room to gate the chamber
        plate_room = None
        for r in game.rooms.values():
            if r["kind"] == KIND_PLATE:
                plate_room = r
                break
        if plate_room:
            # find a hall adjacent to chamber to be the gate
            cx, cy = x, y
            gate = None
            for r in game.rooms.values():
                if r["kind"] == KIND_HALL and abs(r["x"] - cx) + abs(r["y"] - cy) == 1:
                    gate = r
                    break
            if gate:
                room["plate_gate"] = True
                room["plate_target"] = plate_room["id"]
                room["gate_room"] = gate["id"]
    return room


def rng_choice(a, b):
    return random.randint(a, b)


def rng_shuffle(lst):
    random.shuffle(lst)


# --------------------------------------------------------------------------
# Game state
# --------------------------------------------------------------------------

class GameState:
    def __init__(self, code):
        self.code = code
        self.lock = threading.RLock()
        self.players = {}
        self.next_pid = 0
        self.rooms = {}
        self.chamber_id = None
        self.status = "waiting"  # waiting | playing | won
        self.started_at = time.time()
        self.log = []
        self.pending_choices = {}  # cell -> [blueprints]
        self._init_entrance()

    def log_msg(self, msg):
        t = time.strftime("%H:%M")
        self.log.append(f"{t} {msg}")
        if len(self.log) > 40:
            self.log.pop(0)

    def _init_entrance(self):
        rng = random.Random(hash(self.code) & 0xFFFFFFFF)
        entrance = new_room(0, 0, KIND_HALL)
        # give the entrance a couple of doors to explore
        for d in ["N", "S", "E", "W"]:
            if rng.random() < 0.5:
                nx, ny = 0 + DIRS[d][0], 0 + DIRS[d][1]
                if in_bounds(nx, ny):
                    entrance["doors"][d] = cell_key(nx, ny)
        self.rooms[cell_key(0, 0)] = entrance
        self.chamber_id = None

    @property
    def placed_count(self):
        return len(self.rooms)

    def add_player(self, name, is_bot=False):
        with self.lock:
            pid = self.next_pid
            self.next_pid += 1
            start = self.rooms[cell_key(0, 0)]
            p = {
                "id": pid, "name": name, "room": cell_key(0, 0),
                "x": start["x"], "y": start["y"],
                "is_bot": is_bot, "alive": True,
            }
            self.players[pid] = p
            return pid

    def to_dict(self):
        with self.lock:
            return {
                "code": self.code, "status": self.status,
                "rooms": self.rooms, "chamberId": self.chamber_id,
                "players": self.players, "log": self.log,
                "placedCount": self.placed_count,
                "time": round(time.time() - self.started_at, 1),
            }


GAMES = {}
GAMES_LOCK = threading.Lock()


def get_game(code):
    with GAMES_LOCK:
        if code not in GAMES:
            GAMES[code] = GameState(code)
        return GAMES[code]


def random_code():
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(random.choice(chars) for _ in range(4))


# --------------------------------------------------------------------------
# Movement & action logic
# --------------------------------------------------------------------------

def bfs_path(rooms, start, goal):
    from collections import deque
    if start not in rooms or goal not in rooms:
        return []
    prev = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        r = rooms[cur]
        for d, nxt in r["doors"].items():
            if nxt is not None and nxt in rooms and nxt not in prev:
                prev[nxt] = cur
                q.append(nxt)
    if goal not in prev:
        return []
    path = []
    cur = goal
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    return path[::-1]


def target_cell(room, dir_name):
    x, y = room["x"], room["y"]
    dx, dy = DIRS[dir_name]
    return x + dx, y + dy


def apply_action(game, p, action):
    kind = action.get("kind")
    rooms = game.rooms
    room = rooms[p["room"]]

    if kind == "move":
        dir_name = action.get("dir")
        if not dir_name or dir_name not in DIRS:
            return {"error": "no direction"}
        if room["doors"][dir_name] is None:
            return {"error": "no door"}
        nxt_key = room["doors"][dir_name]

        # already placed -> normal move
        if nxt_key in rooms:
            nr = rooms[nxt_key]
            if nr["kind"] == KIND_CHAMBER:
                chamber = rooms.get(game.chamber_id)
                if chamber and chamber.get("plate_gate") and not chamber.get("plates_satisfied"):
                    return {"error": "chamber gate closed"}
                if not p.get("has_key"):
                    return {"error": "need key"}
            p["room"] = nxt_key
            nr = rooms[nxt_key]
            p["x"], p["y"] = nr["x"], nr["y"]
            check_win(game)
            return {"moved": nxt_key}

        # unexplored -> generate choices
        nx, ny = target_cell(room, dir_name)
        if not in_bounds(nx, ny):
            return {"error": "out of bounds"}
        cell = cell_key(nx, ny)
        rng = random.Random(hash(game.code + cell) & 0xFFFFFFFF)
        choices = generate_choices(game.placed_count, rng)
        game.pending_choices[cell] = {"choices": choices, "from_dir": dir_name}

        # bots auto-pick: prefer chamber, else first
        if p.get("is_bot"):
            pick = 0
            for i, c in enumerate(choices):
                if c["kind"] == KIND_CHAMBER:
                    pick = i
                    break
            placed = place_room(game, nx, ny, choices[pick], dir_name)
            game.pending_choices.pop(cell, None)
            p["room"] = cell
            p["x"], p["y"] = nx, ny
            if placed["kind"] == KIND_CHAMBER:
                play_log(game, f"{p['name']} reveals the Prince's Chamber.")
            return {"placed": cell, "chosen": choices[pick]["kind"]}

        # human: return the choices to pick from
        return {"needs_choice": True, "cell": cell,
                "choices": [c["kind"] for c in choices]}

    if kind == "choose_room":
        cell = action.get("cell")
        index = action.get("index")
        if cell not in game.pending_choices:
            return {"error": "no pending choice"}
        data = game.pending_choices[cell]
        choices = data["choices"]
        if not isinstance(index, int) or index < 0 or index >= len(choices):
            return {"error": "bad index"}
        from_dir = data["from_dir"]
        cx, cy = (int(v) for v in cell.split(","))
        placed = place_room(game, cx, cy, choices[index], from_dir)
        game.pending_choices.pop(cell, None)
        p["room"] = cell
        p["x"], p["y"] = cx, cy
        if placed["kind"] == KIND_CHAMBER:
            play_log(game, f"{p['name']} reveals the Prince's Chamber!")
        else:
            play_log(game, f"{p['name']} chooses a {placed['kind']} room.")
        return {"placed": cell, "chosen": placed["kind"]}

    if kind == "pick_key":
        if room["kind"] == KIND_KEY and not room["solved"]:
            room["solved"] = True
            p["has_key"] = True
            return {"got_key": True}
        return {"error": "no key here"}

    if kind == "rune":
        if room["puzzle"] and room["puzzle"]["type"] == "rune" and not room["solved"]:
            puz = room["puzzle"]
            guess = action.get("guess")
            if isinstance(guess, list) and len(guess) == 3:
                puz["guess"] = [int(x) if x is not None else None for x in guess]
                if puz["guess"] == puz["target"]:
                    room["solved"] = True
                    chamber = rooms.get(game.chamber_id)
                    if chamber and chamber.get("plate_gate"):
                        chamber["plates_satisfied"] = True
                    p["has_key"] = True
                    p["last_action"] = "solved the rune lock"
                    return {"solved": True}
                return {"wrong": True}
        return {"error": "no rune puzzle"}

    return {"error": "unknown action"}


def play_log(game, msg):
    game.log_msg(msg)


def update_plates(game):
    """Open the chamber gate once enough players hold the plates (stays open)."""
    chamber = game.rooms.get(game.chamber_id)
    if chamber and chamber.get("plate_gate") and not chamber.get("plates_satisfied"):
        plate_room = game.rooms.get(chamber.get("plate_target"))
        if plate_room:
            on_plates = sum(
                1 for pl in game.players.values()
                if pl["alive"] and pl["room"] == chamber.get("plate_target")
            )
            if on_plates >= plate_room["plates"]:
                chamber["plates_satisfied"] = True
                play_log(game, "The pressure plates hold — the gate to the chamber opens!")


def check_win(game):
    """If every alive player stands in the chamber, the manor is won."""
    chamber_id = game.chamber_id
    if chamber_id is None:
        return
    alive = [p for p in game.players.values() if p["alive"]]
    if not alive:
        return
    if all(p["room"] == chamber_id for p in alive):
        game.status = "won"
        play_log(game, "The companions stand within the Prince's Chamber. The manor is won!")


# --------------------------------------------------------------------------
# Bot AI
# --------------------------------------------------------------------------

def bot_tick(game):
    with game.lock:
        if game.status != "playing":
            return
        for p in game.players.values():
            if not p["is_bot"] or not p["alive"]:
                continue
            room = game.rooms[p["room"]]

            # solve rune if present
            if room["puzzle"] and not room["solved"]:
                puz = room["puzzle"]
                if puz["type"] == "rune" and puz["guess"] == [None, None, None]:
                    puz["guess"] = list(puz["target"])
                    room["solved"] = True
                    p["has_key"] = True
                    continue

            # pick up key if on it
            if room["kind"] == KIND_KEY and not room["solved"]:
                room["solved"] = True
                p["has_key"] = True

            chamber = game.rooms.get(game.chamber_id)

            # head to chamber if it exists and gate is open (or no gate)
            if chamber and p["room"] != game.chamber_id:
                need_key = not p.get("has_key")
                gate_open = not chamber.get("plate_gate") or chamber.get("plates_satisfied")
                if gate_open and not need_key:
                    step_toward(game, p, game.chamber_id)
                    continue
                # go solve/collect first
                if need_key:
                    # find nearest key room or rune room
                    target = find_key_source(game, p)
                    if target:
                        step_toward(game, p, target)
                        continue
                if chamber.get("plate_gate") and not chamber.get("plates_satisfied"):
                    pr = chamber.get("plate_target")
                    if pr:
                        step_toward(game, p, pr)
                        continue

            # otherwise explore: move through an unexplored door if any
            exp_door = None
            for d in DIRS:
                if room["doors"][d] is not None and room["doors"][d] not in game.rooms:
                    exp_door = d
                    break
            if exp_door:
                # bot auto-chooses via move action (handled in apply_action)
                apply_action(game, p, {"kind": "move", "dir": exp_door})
                continue

            # else wander to a random placed room
            if len(game.rooms) > 1:
                others = [r for r in game.rooms if r != p["room"]]
                if others:
                    step_toward(game, p, random.choice(others))


def find_key_source(game, p):
    """Find nearest unsolved key room or rune room."""
    best, best_dist = None, 1e9
    for key, r in game.rooms.items():
        if r["kind"] == KIND_KEY and not r["solved"]:
            d = bfs_dist(game.rooms, p["room"], key)
            if d is not None and d < best_dist:
                best, best_dist = key, d
        elif r["puzzle"] and not r["solved"]:
            d = bfs_dist(game.rooms, p["room"], key)
            if d is not None and d < best_dist:
                best, best_dist = key, d
    return best


def bfs_dist(rooms, start, goal):
    path = bfs_path(rooms, start, goal)
    return len(path) - 1 if path else None


def step_toward(game, p, target_key):
    if p["room"] == target_key:
        return
    path = bfs_path(game.rooms, p["room"], target_key)
    if not path or len(path) < 2:
        return
    nxt = path[1]
    r = game.rooms[p["room"]]
    # find direction to nxt
    for d in DIRS:
        if r["doors"][d] == nxt:
            p["room"] = nxt
            t = game.rooms[nxt]
            p["x"], p["y"] = t["x"], t["y"]
            return


# --------------------------------------------------------------------------
# WSGI application
# --------------------------------------------------------------------------

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".mp3": "audio/mpeg",
    ".js": "application/javascript",
    ".css": "text/css",
    ".ico": "image/x-icon",
}

STATUS_TEXT = {
    200: "200 OK", 400: "400 Bad Request", 404: "404 Not Found", 500: "500 Internal Server Error",
}


def read_static(relpath):
    path = os.path.join(HERE, relpath)
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(HERE)):
        return None
    try:
        with open(real, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


def json_response(start_response, code, obj):
    body = json.dumps(obj).encode("utf-8")
    headers = [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
        ("Access-Control-Allow-Origin", "*"),
        ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
        ("Access-Control-Allow-Headers", "Content-Type"),
    ]
    start_response(STATUS_TEXT.get(code, str(code) + " "), headers)
    return [body]


def static_response(start_response, relpath):
    data = read_static(relpath)
    if data is None:
        start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "9")])
        return [b"not found"]
    ext = os.path.splitext(relpath)[1].lower()
    ctype = CONTENT_TYPES.get(ext, "application/octet-stream")
    headers = [("Content-Type", ctype), ("Content-Length", str(len(data)))]
    start_response("200 OK", headers)
    return [data]


def read_body(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH", 0))
    except ValueError:
        length = 0
    if length <= 0:
        return {}
    raw = environ["wsgi.input"].read(length)
    try:
        return json.loads(raw or b"{}")
    except Exception:
        return None


def application(environ, start_response):
    path = environ.get("PATH_INFO", "/") or "/"
    query = environ.get("QUERY_STRING", "")
    parsed = urlparse(path + "?" + query)
    method = environ.get("REQUEST_METHOD", "GET")

    if method == "OPTIONS":
        start_response("204 No Content", [
            ("Access-Control-Allow-Origin", "*"),
            ("Access-Control-Allow-Methods", "GET, POST, OPTIONS"),
            ("Access-Control-Allow-Headers", "Content-Type"),
        ])
        return [b""]

    # ---- static files ----
    if path == "/" or path == "/index.html":
        return static_response(start_response, "index.html")
    if path == "/title_bg.jpg":
        return static_response(start_response, "title_bg.jpg")
    if path.startswith("/assets/") or path.startswith("/audio/"):
        sub = "assets" if path.startswith("/assets/") else "audio"
        name = path.split("/", 2)[2]
        if "/" in name or ".." in name:
            start_response("400 Bad Request", [("Content-Type", "text/plain")])
            return [b"bad path"]
        return static_response(start_response, os.path.join(sub, name))

    # ---- API ----
    if path == "/state" and method == "GET":
        qs = parse_qs(parsed.query)
        code = qs.get("code", [None])[0]
        if not code:
            return json_response(start_response, 400, {"error": "missing code"})
        game = get_game(code.upper())
        with game.lock:
            update_plates(game)
            return json_response(start_response, 200, game.to_dict())

    if path == "/join" and method == "POST":
        payload = read_body(environ)
        if payload is None:
            return json_response(start_response, 400, {"error": "bad json"})
        code = (payload.get("code") or "").strip().upper()
        name = (payload.get("name") or "Player").strip()[:20] or "Player"
        if not re.fullmatch(r"[A-Z2-9]{4}", code):
            return json_response(start_response, 400, {"error": "invalid room code"})
        game = get_game(code)
        with game.lock:
            pid = game.add_player(name)
            game.status = "playing"
            return json_response(start_response, 200, {
                "ok": True, "pid": pid, "code": game.code, "state": game.to_dict(),
            })

    if path == "/action" and method == "POST":
        payload = read_body(environ)
        if payload is None:
            return json_response(start_response, 400, {"error": "bad json"})
        code = (payload.get("code") or "").strip().upper()
        pid = payload.get("pid")
        action = payload.get("action")
        if not isinstance(action, dict):
            return json_response(start_response, 400, {"error": "invalid action"})
        if not re.fullmatch(r"[A-Z2-9]{4}", code):
            return json_response(start_response, 400, {"error": "invalid room code"})
        game = get_game(code)
        with game.lock:
            p = game.players.get(pid)
            if not p:
                return json_response(start_response, 400, {"error": "not in room"})
            if game.status != "playing":
                return json_response(start_response, 400, {"error": "not playing"})
            update_plates(game)
            result = apply_action(game, p, action)
            update_plates(game)
            check_win(game)
            return json_response(start_response, 200, {"ok": True, "state": game.to_dict(), "result": result})

    start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "9")])
    return [b"not found"]


# --------------------------------------------------------------------------
# Bot loop + local server
# --------------------------------------------------------------------------

def bot_loop():
    while True:
        for game in list(GAMES.values()):
            try:
                bot_tick(game)
            except Exception:
                pass
        time.sleep(1.0)


def main():
    get_game(random_code())
    threading.Thread(target=bot_loop, daemon=True).start()
    httpd = make_server("0.0.0.0", PORT, application)
    print(f"The Shifting Manor server on http://0.0.0.0:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
