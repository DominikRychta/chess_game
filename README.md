# Socket Chess

Two-player chess in the browser. Flask + Socket.IO server, `python-chess` for
rules (all moves validated server-side), vanilla JS frontend.

## Run

```bash
pip install -r requirements.txt
python3 app.py
```

- Local: http://localhost:5000
- Other players on your network: http://<your-ip>:5000 (shown at startup)

One player clicks **Create game**, shares the 4-letter code (or the copied
invite link); the other clicks **Join**. First joiner plays White.

## Features

- Real-time moves over WebSocket (HTTP long-polling fallback)
- Legal-move dots, capture rings, last-move and check highlights
- Board flips for Black; SAN move list; captured pieces
- Turn/check/checkmate/stalemate/draw detection, resignation, rematch
  (colors swap every rematch)
- Spectator seats once both colors are taken
- Page-reload safe: your seat is restored via a localStorage token

## Tests

```bash
python3 app.py &        # start the server
python3 test_e2e.py     # two scripted clients play full games
```

## Notes

- Game state lives in memory; restarting the server drops all games.
- Dev server binds 0.0.0.0:5000. To play across the internet (not LAN),
  put it behind a tunnel (`ssh -R`, cloudflared, ngrok) or a real deployment.
