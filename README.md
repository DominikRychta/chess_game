# Socket Chess

A real-time two-player chess web app built with Flask and Socket.IO. The Python
backend uses `python-chess` to validate every move, while the frontend uses
vanilla JavaScript.

## Prerequisites

- Python 3.10 or newer
- `pip`
- Optional: Docker and Kubernetes for container deployment

## Setup

Clone the repository and enter the project directory:

```bash
git clone https://github.com/DominikRychta/chess_game.git
cd chess_game
```

Create a virtual environment and install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On Windows, activate the virtual environment with:

```powershell
.venv\Scripts\Activate.ps1
```

## Run

```bash
python app.py
```

- Local: http://localhost:5000
- Other devices on the network: use the network address printed at startup,
  for example `http://192.168.10.20:5000`

One player clicks **Create game**, shares the 4-letter code or copied invite
link, and the other player clicks **Join**. The first joining player plays
White.

## Tests

Start the server in one terminal:

```bash
python app.py
```

Run the end-to-end test in another terminal:

```bash
python test_e2e.py
```

## Features

- Real-time moves over WebSocket (HTTP long-polling fallback)
- Server-side legal-move validation
- Legal-move dots, capture rings, last-move and check highlights
- Board flips for Black; SAN move list and captured pieces
- Turn, check, checkmate, stalemate and draw detection
- Resignation and rematch support (colors swap every rematch)
- Spectator seats once both colors are taken
- Page-reload safe: your seat is restored via a localStorage token

## Docker

Build the Docker image:

```bash
docker build -t chess-game:latest .
```

Run the container:

```bash
docker run --rm -p 5000:5000 --name chess-game chess-game:latest
```

Open http://localhost:5000. Stop the container with:

```bash
docker stop chess-game
```

## Kubernetes

The app can be deployed to Kubernetes after it is containerized. A Kubernetes
`Deployment` should run the Flask/Socket.IO container, and a `Service` should
expose port `5000`. For external access, add an `Ingress` or a `LoadBalancer`
service, depending on the cluster environment.

A basic deployment should initially use one replica. Scaling to more replicas
requires a shared session/Socket.IO store and session affinity; otherwise a
player's WebSocket connection and game updates may be handled by different pods.

## Notes

- Game state lives in memory. Restarting the server or a Kubernetes pod drops
  all current games.
- The development server binds to `0.0.0.0:5000`. It is intended for development
  and local network testing, not production deployment.
- A production deployment should use a production WSGI server and appropriate
  Kubernetes health probes, secrets and TLS configuration.
