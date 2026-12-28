# The Shifting Manor

A **co-op multiplayer puzzle roguelite** inspired by *Blue Prince*. The manor
is built dynamically: every door you open offers **three room choices**, and
you decide what takes shape beyond it. Explore in a **top-down third-person
board-game view**, watching your explorer move in real time, collect keys,
solve the rune lock, hold pressure plates together, and reach the
**Prince's Chamber** together.

Built with a zero-dependency Python WSGI server and an HTML5 Canvas client.
No build step, no npm, no frameworks — just Python + static files.

## Features

- **Top-down third-person view** — see your explorer character move in real time (arrow keys / WASD), with wall/door collision, in a cohesive board-game style
- **Drafting mechanic** — each unexplored door offers 3 room blueprints to choose from (the Blue Prince way)
- **Co-op multiplayer** — share a room code, play with friends (or bot companions); other players appear as character sprites in the same room
- **Roguelite** — the manor grows and shifts as you choose, never the same twice
- **Puzzles** — rune lock (set 3 symbols), pressure plates (need 2 players)
- **Guidance** — minimap shows explored rooms, players, and the chamber
- **Pixel-art assets** — floor, walls, doors, character sprites, UI textures (PNG), all in a unified board-game style
- **Audio** — narrated events + synthesized sound effects (WebAudio)
- **Zero dependencies** — Python standard library only

## How to play

1. Arrow keys / `WASD` — move your explorer around the room in real time
2. Walk into a door to move through it; unexplored doors pause and offer **three room choices** to place
3. `E` — interact when near an object (take key, examine rune lock)
4. Each player needs a **key** to enter the chamber; the gate needs **2 players
   on the plates** (or the rune lock solved)
5. Explore, choose wisely, and reach the **Prince's Chamber** together to win

## Room types you can choose

| Room | What it does |
|---|---|
| **Hall** | A corridor — more doors to explore |
| **Key Room** | A key to pick up (needed for the chamber) |
| **Rune Room** | A rune lock puzzle — solve it for a key |
| **Plate Room** | Two pressure plates — hold them together to open the gate |
| **Chamber** | The Prince's Chamber — the goal |

The Chamber appears as a choice more often as you explore deeper, so the
manor is always winnable.

## Project structure

```
mansion/
├── server.py          # WSGI server + game logic (stdlib only)
├── index.html         # Top-down third-person client (canvas + audio)
├── assets/           # Pixel-art PNG sprites & textures
└── audio/            # Narration MP3s
```

## Run locally

Requires Python 3.8+.

```bash
python server.py
# → http://localhost:8000
```

Open the URL, enter a name, and play. Leave the room code blank for a new
manor, or share the 4-letter code with a friend to play together.

## Deploy to a free host

The server is a standard **WSGI application** (`application` in `server.py`),
so it deploys on any free Python/WSGI host. Two recommended options:

### Option A — PythonAnywhere (easiest, free, no credit card)

1. Sign up at [pythonanywhere.com](https://www.pythonanywhere.com) (free tier)
2. Push this repo to GitHub (see below)
3. In PythonAnywhere: **Files → Upload** the repo files, or clone from GitHub
4. Open a **Bash** console and run: `pip install --no-deps .` (not needed — no deps)
5. Go to **Web** → **Add a new web app** → domain `yourname.pythonanywhere.com`
6. Set **Source code** to your repo folder, **Working directory** to the repo root
7. Set the **WSGI configuration file** to `server.py` (module: `application`)
8. Reload. The game is live at `https://yourname.pythonanywhere.com`

> Note: PythonAnywhere free tier runs a single web process. The bot companions
> run in a background thread inside the WSGI app, which works on the free tier.

### Option B — Render / Glitch / Fly (free tier)

Any host that can run a Python WSGI app works. Point it at `server.py`'s
`application` object, or run `python server.py` as the start command.

## Push to GitHub

```bash
# from the repo root
git init
git add .
git commit -m "The Shifting Manor: co-op first-person puzzle roguelite"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/shifting-manor.git
git push -u origin main
```

Then deploy from the GitHub repo on your chosen free host.

## Game design notes

Designed to address common critiques of roguelite-puzzle games (drawn from
*Blue Prince* community feedback):

- **Always solvable** — the Chamber appears as a choice as you explore deeper, so the manor is always winnable
- **Clear feedback** — minimap, visual prompts, and room-choice previews
- **Intuitive** — context-aware interaction prompts, minimal text, obvious iconography
- **Player agency** — the drafting mechanic puts room-by-room choices in your hands, like Blue Prince
- **Co-op first** — plates, shared puzzles, real-time player positions

## License

MIT — free to use, modify, and host.
