#!/usr/bin/env python3
"""
The Shifting Manor — multiplayer co-op puzzle roguelite (Blue Prince inspired).
Portable WSGI server (Python stdlib only, zero dependencies).

Runs locally:      python server.py
Deploys anywhere:  any WSGI host (PythonAnywhere, Render, Glitch, Fly, etc.)

Game concept:
  - A manor of connected rooms is generated fresh every "day".
  - Players explore, collect keys, solve room puzzles (rune lock).
  - Co-op: pressure plates need 2 players standing on them to open doors.
  - Goal each day: reach the Prince's Chamber (door needs a key).
  - Clear 3 days to win.
"""

import json
import os
import random
import re
import threading
import time
from urllib.parse import urlparse, parse_qs, unquote
from wsgiref.simple_server import make_server

PORT = int(os.environ.get("PORT", "8000"))
HERE = os.path.dirname(os.path.abspath(__file__))

MAX_DAY = 3

# --------------------------------------------------------------------------
# Room layout generation
# --------------------------------------------------------------------------

def generate_manor(seed):
    """Generate a connected manor of rooms on a grid."""
    rng = random.Random(seed)
    W, H = 9, 9
    rooms = {}
    next_id = 0

    def add_room(x, y, kind):
        nonlocal next_id
        rid = next_id
        next_id += 1
        rooms[rid] = {
            "id": rid, "x": x, "y": y, "kind": kind,
            "doors": {"N": None, "S": None, "E": None, "W": None},
            "solved": False, "puzzle": None, "plates": 0, "plate_target": None,
        }
        return rid

    KIND_HALL = "hall"
    KIND_PLATE = "plate"
    KIND_PUZZLE = "puzzle"
    KIND_CHAMBER = "chamber"
    KIND_KEY = "key"

    start = add_room(2, 2, KIND_HALL)
    frontier = [start]
    occupied = {(2, 2)}
    target_count = rng.randint(18, 24)
    chamber_id = None

    while len(rooms) < target_count:
        progressed = False
        for parent in list(frontier):
            if len(rooms) >= target_count:
                break
            px, py = rooms[parent]["x"], rooms[parent]["y"]
            for dx, dy, dir_name, opp in [(1, 0, "E", "W"), (-1, 0, "W", "E"),
                                          (0, 1, "S", "N"), (0, -1, "N", "S")]:
                nx, ny = px + dx, py + dy
                if (nx, ny) in occupied or not (0 <= nx < W and 0 <= ny < H):
                    continue
                kind = KIND_HALL
                if len(rooms) == target_count - 1:
                    kind = KIND_CHAMBER
                    chamber_id = len(rooms)
                rid = add_room(nx, ny, kind)
                rooms[parent]["doors"][dir_name] = rid
                rooms[rid]["doors"][opp] = parent
                occupied.add((nx, ny))
                frontier.append(rid)
                progressed = True
                break
            if progressed:
                break
        if not progressed:
            break

    if chamber_id is None:
        far = max(rooms, key=lambda r: rooms[r]["x"] + rooms[r]["y"])
        rooms[far]["kind"] = KIND_CHAMBER
        chamber_id = far

    # Convert some hall rooms into special rooms (never the entrance room 0)
    halls = [r for r in rooms if rooms[r]["kind"] == KIND_HALL and r != 0]
    rng.shuffle(halls)
    plate_room = None
    puzzle_room = None
    for r in halls:
        if plate_room is None:
            plate_room = r
            rooms[r]["kind"] = KIND_PLATE
            rooms[r]["plates"] = 2
        elif puzzle_room is None:
            puzzle_room = r
            rooms[r]["kind"] = KIND_PUZZLE
        else:
            break
    for r in halls:
        if len([k for k in rooms if rooms[k]["kind"] == KIND_KEY]) >= 2:
            break
        if r not in (plate_room, puzzle_room):
            rooms[r]["kind"] = KIND_KEY

    # Plate room opens the door to the chamber's corridor: link plate target.
    if plate_room is not None:
        gate = None
        cx, cy = rooms[chamber_id]["x"], rooms[chamber_id]["y"]
        for r in rooms:
            if r == chamber_id:
                continue
            if rooms[r]["kind"] == KIND_HALL and abs(rooms[r]["x"] - cx) + abs(rooms[r]["y"] - cy) == 1:
                gate = r
                break
        if gate is not None:
            rooms[plate_room]["plate_target"] = gate
            for d, rid in rooms[gate]["doors"].items():
                if rid == chamber_id:
                    opp = {"N": "S", "S": "N", "E": "W", "W": "E"}[d]
                    rooms[chamber_id]["doors"][opp] = gate
                    rooms[chamber_id]["plate_gate"] = True
                    rooms[chamber_id]["plate_target"] = plate_room
                    rooms[chamber_id]["gate_room"] = gate
                    break

    # Puzzle: rune lock (set 3 symbols) — solved by any player
    if puzzle_room is not None:
        rooms[puzzle_room]["puzzle"] = {
            "type": "rune",
            "target": [rng.randrange(4) for _ in range(3)],
            "guess": [None, None, None],
        }

    return rooms, chamber_id

# --------------------------------------------------------------------------
# Game state
# --------------------------------------------------------------------------

class GameState:
    def __init__(self, code):
        self.code = code
        self.lock = threading.RLock()
        self.players = {}
        self.next_pid = 0
        self.day = 1
        self.rooms = None
        self.chamber_id = None
        self.status = "waiting"
        self.started_at = time.time()
        self.log = []
        self.regenerate(seed=hash(code) & 0xFFFFFFFF)

    def log_msg(self, msg):
        t = time.strftime("%H:%M")
        self.log.append(f"{t} {msg}")
        if len(self.log) > 40:
            self.log.pop(0)

    def regenerate(self, seed):
        self.rooms, self.chamber_id = generate_manor(seed + self.day * 7919)
        for p in self.players.values():
            p["room"] = 0
            p["x"] = self.rooms[0]["x"]
            p["y"] = self.rooms[0]["y"]

    def add_player(self, name, is_bot=False):
        with self.lock:
            pid = self.next_pid
            self.next_pid += 1
            start = self.rooms[0]
            p = {
                "id": pid, "name": name, "room": 0,
                "x": start["x"], "y": start["y"],
                "is_bot": is_bot, "alive": True,
            }
            self.players[pid] = p
            return pid

    def to_dict(self):
        with self.lock:
            return {
                "code": self.code, "day": self.day, "status": self.status,
                "maxDay": MAX_DAY, "rooms": self.rooms, "chamberId": self.chamber_id,
                "players": self.players, "log": self.log,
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
# Bot AI
# --------------------------------------------------------------------------

def bfs_path(rooms, start, goal):
    from collections import deque
    prev = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            break
        r = rooms[cur]
        for d, nxt in r["doors"].items():
            if nxt is not None and nxt not in prev:
                prev[nxt] = cur
                q.append(nxt)
    if goal not in prev:
        return []
    path = []
    cur = goal
    while cur is not None:
        path.append(cur)
        cur = prev[cur]
    path.reverse()
    return path


def step_toward(game, p, target_room_id):
    if p["room"] == target_room_id:
        return
    path = bfs_path(game.rooms, p["room"], target_room_id)
    if not path or len(path) < 2:
        return
    nxt = path[1]
    r = game.rooms[p["room"]]
    if any(r["doors"][d] == nxt for d in r["doors"]):
        p["room"] = nxt
        target = game.rooms[nxt]
        p["x"], p["y"] = target["x"], target["y"]


def pick_unexplored(game, p):
    visited = set(p.get("visited", []))
    if not visited:
        p["visited"] = [p["room"]]
    cands = [r for r in game.rooms if r not in visited]
    if not cands:
        return None
    for r in cands:
        if bfs_path(game.rooms, p["room"], r):
            return r
    return None


def bot_tick(game):
    """Simple bot behaviour: wander toward unexplored rooms, solve puzzles,
    stand on plates when needed, head to chamber when it can."""
    with game.lock:
        if game.status != "playing":
            return
        for p in game.players.values():
            if not p["is_bot"] or not p["alive"]:
                continue
            room = game.rooms[p["room"]]

            if room["puzzle"] and not room["solved"]:
                puz = room["puzzle"]
                if puz["type"] == "rune":
                    if puz["guess"] == [None, None, None]:
                        puz["guess"] = list(puz["target"])
                        room["solved"] = True
                        p["last_action"] = "solved rune lock"
                    continue

            chamber = game.rooms.get(game.chamber_id)
            if chamber and chamber.get("plate_gate") and not chamber.get("plates_satisfied"):
                plate_room_id = chamber.get("plate_target")
                if plate_room_id is not None and p["room"] != plate_room_id:
                    step_toward(game, p, plate_room_id)
                    continue

            if chamber and p["room"] != game.chamber_id:
                if chamber.get("plate_gate") and not chamber["plates_satisfied"]:
                    if p["room"] != chamber.get("gate_room"):
                        step_toward(game, p, chamber.get("gate_room"))
                    continue
                step_toward(game, p, game.chamber_id)
                continue

            target = pick_unexplored(game, p)
            if target is not None and target != p["room"]:
                step_toward(game, p, target)


# --------------------------------------------------------------------------
# Action handling (shared by WSGI + local)
# --------------------------------------------------------------------------

def apply_action(game, p, action):
    kind = action.get("kind")
    rooms = game.rooms
    room = rooms[p["room"]]

    if kind == "move":
        target = action.get("room")
        if target is None:
            return {"error": "no target"}
        if not any(room["doors"][d] == target for d in room["doors"]):
            return {"error": "no door"}
        nr = rooms[target]
        if nr["kind"] == "chamber":
            chamber = rooms[game.chamber_id]
            if chamber.get("plate_gate") and not chamber.get("plates_satisfied"):
                return {"error": "chamber gate closed"}
            if not p.get("has_key"):
                return {"error": "need key"}
        p["room"] = target
        p["x"], p["y"] = nr["x"], nr["y"]
        if target not in p.setdefault("visited", []):
            p["visited"].append(target)
        check_day_clear(game)
        return {"moved": target}

    if kind == "pick_key":
        if room["kind"] == "key" and not room["solved"]:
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
                    chamber = rooms[game.chamber_id]
                    if chamber.get("plate_gate"):
                        chamber["plates_satisfied"] = True
                    p["has_key"] = True
                    p["last_action"] = "solved the rune lock"
                    return {"solved": True}
                return {"wrong": True}
        return {"error": "no rune puzzle"}

    if kind == "plates":
        return {"ok": True}

    return {"error": "unknown action"}


def check_day_clear(game):
    """If every alive player stands in the chamber, advance the day or win."""
    chamber_id = game.chamber_id
    if chamber_id is None:
        return
    alive = [p for p in game.players.values() if p["alive"]]
    if not alive:
        return
    if all(p["room"] == chamber_id for p in alive):
        game.day += 1
        if game.day > MAX_DAY:
            game.status = "won"
            return
        game.regenerate(seed=hash(game.code) & 0xFFFFFFFF)
        for p in game.players.values():
            p["has_key"] = False
            p["last_action"] = None
        game.log_msg(f"Day {game.day}: the manor rearranges itself...")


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
                game.log_msg("The pressure plates hold — the gate to the chamber opens!")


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


def read_static(relpath):
    path = os.path.join(HERE, relpath)
    # prevent path traversal
    real = os.path.realpath(path)
    if not real.startswith(os.path.realpath(HERE)):
        return None
    try:
        with open(real, "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


STATUS_TEXT = {
    200: "200 OK", 400: "400 Bad Request", 404: "404 Not Found", 500: "500 Internal Server Error",
}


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


def application(environ, start_response):
    # PATH_INFO excludes the query string in WSGI; it lives in QUERY_STRING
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
        action = payload.get("action") or {}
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
            return json_response(start_response, 200, {"ok": True, "state": game.to_dict(), "result": result})

    start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "9")])
    return [b"not found"]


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
        time.sleep(1.2)


def main():
    # Pre-generate a default game for instant play
    get_game(random_code())
    threading.Thread(target=bot_loop, daemon=True).start()
    httpd = make_server("0.0.0.0", PORT, application)
    print(f"The Shifting Manor server on http://0.0.0.0:{PORT}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
