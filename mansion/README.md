# The Shifting Manor

A **co-op multiplayer puzzle roguelite** inspired by *Blue Prince*. Every dawn,
a manor's corridors rearrange themselves. Explore in **first-person**, collect
keys, solve the rune lock, hold pressure plates together, and reach the
**Prince's Chamber** — clear 3 days to win.

Built with a zero-dependency Python WSGI server and an HTML5 Canvas client.
No build step, no npm, no frameworks — just Python + static files.

## Features

- **First-person POV** movement (arrow keys / WASD) through a grid of rooms
- **Co-op multiplayer** — share a room code, play with friends (or bot companions)
- **Roguelite** — the manor is regenerated fresh every "day"
- **Puzzles** — rune lock (set 3 symbols), pressure plates (need 2 players)
- **Guidance** — rotating compass points to the chamber, minimap, day progress
- **Pixel-art assets** — floor, walls, doors, sprites, UI textures (PNG)
- **Audio** — narrated events + synthesized sound effects (WebAudio)
- **Zero dependencies** — Python standard library only

## How to play

1. Arrow keys / `WASD` — move through doors
2. `E` — interact (take key, examine rune lock, enter chamber)
3. The **compass** always points toward the Prince's Chamber
4. Each player needs a **key** to enter the chamber; the gate needs **2 players
   on the plates** (or the rune lock solved)
5. Clear all **3 days** to win

## Project structure

```
mansion/
├── server.py          # WSGI server + game logic (stdlib only)
├── index.html         # First-person client (canvas + audio)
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

- **Always solvable** — layouts are guaranteed reachable, no dead ends
- **Clear feedback** — compass, minimap, day pips, and visual prompts
- **Intuitive** — context-aware interaction prompts, minimal text
- **Tight scope** — 3 days, clean win, no grind
- **Co-op first** — plates, shared puzzles, real-time player positions

## License

MIT — free to use, modify, and host.
