"""Real-time browser chess — Flask + Socket.IO + python-chess.

Two players per game room. Whoever opens the page can create a game and
share the link/code; the second browser joins as the opposite color.
All moves are validated server-side with python-chess, so the client can
never desync or cheat the board state.
"""
from __future__ import annotations

import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import chess
from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room, leave_room

HOST = "0.0.0.0"
PORT = 5000
GAME_TTL = 6 * 3600  # drop idle games after 6 h
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
SEATS = ("white", "black")

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
socketio = SocketIO(app, cors_allowed_origins="*")

games: dict[str, "Game"] = {}
sessions: dict[str, dict[str, Any]] = {}  # sid -> {"code": str, "seat": str|None}
lock = threading.Lock()


@dataclass
class Game:
    code: str
    board: chess.Board = field(default_factory=chess.Board)
    seats: dict[str, Optional[str]] = field(
        default_factory=lambda: {"white": None, "black": None})
    names: dict[str, str] = field(
        default_factory=lambda: {"white": "White", "black": "Black"})
    tokens: dict[str, str] = field(
        default_factory=lambda: {"white": "", "black": ""})
    spectators: set[str] = field(default_factory=set)
    sans: list[str] = field(default_factory=list)
    captured: dict[str, list[dict[str, str]]] = field(
        default_factory=lambda: {"white": [], "black": []})
    last: Optional[dict[str, str]] = None
    outcome: Optional[dict[str, str]] = None  # set on resignation
    touched: float = field(default_factory=time.time)


# ---------------------------------------------------------------- helpers

def _new_code() -> str:
    while True:
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
        if code not in games:
            return code


def _new_token() -> str:
    return secrets.token_hex(16)


def _other(seat: str) -> str:
    return "black" if seat == "white" else "white"


def _online(game: Game) -> bool:
    return any(game.seats.values()) or bool(game.spectators)


def _cleanup() -> None:
    now = time.time()
    for code in [c for c, g in games.items()
                 if now - g.touched > GAME_TTL and not _online(g)]:
        games.pop(code, None)


def _detach(sid: str) -> None:
    """Remove a socket from whatever game it was attached to (caller holds lock)."""
    prev = sessions.pop(sid, None)
    if not prev:
        return
    game = games.get(prev["code"])
    if not game:
        return
    if prev["seat"] and game.seats.get(prev["seat"]) == sid:
        game.seats[prev["seat"]] = None
    game.spectators.discard(sid)
    if not _online(game):
        game.touched = time.time()


def status_of(game: Game) -> dict:
    board = game.board
    if game.outcome:
        return {"game_over": True, "result": game.outcome["result"],
                "reason": game.outcome["reason"], "check": False}
    over = board.is_game_over()
    reason = ""
    if board.is_checkmate():
        reason = "checkmate"
    elif over and board.outcome():
        reason = board.outcome().reason
    return {"game_over": over, "result": board.result() if over else "*",
            "reason": reason, "check": board.is_check() and not over}


def state_payload(game: Game) -> dict:
    board = game.board
    legal: dict[str, list[str]] = {}
    if not status_of(game)["game_over"]:
        for mv in board.legal_moves:
            legal.setdefault(mv.uci()[:2], []).append(mv.uci())
    return {
        "code": game.code,
        "fen": board.fen(),
        "turn": "white" if board.turn else "black",
        "legal": legal,
        "moves": list(game.sans),
        "captured": game.captured,
        "last": game.last,
        "status": status_of(game),
        "players": {seat: {"name": game.names[seat],
                           "online": game.seats[seat] is not None}
                    for seat in SEATS},
        "spectators": len(game.spectators),
    }


def broadcast_state(game: Game) -> None:
    socketio.emit("state", state_payload(game), to=game.code)


def notice(game: Game, message: str) -> None:
    socketio.emit("notice", {"message": message}, to=game.code)


def _victim(board: chess.Board, move: chess.Move) -> Optional[dict]:
    """Piece captured by `move` in `board` (before the push), if any."""
    if board.is_en_passant(move):
        return {"t": "p", "c": "b" if board.turn else "w"}
    piece = board.piece_at(move.to_square)
    if piece:
        return {"t": piece.symbol().lower(),
                "c": "w" if piece.color == chess.WHITE else "b"}
    return None


# ---------------------------------------------------------------- routes

@app.route("/")
def index() -> str:
    return render_template("index.html")


# ------------------------------------------------------- socket events

@socketio.on("join")
def on_join(data: dict | None) -> None:
    sid = request.sid
    data = data or {}
    name = (str(data.get("name") or "").strip() or "Guest")[:20]
    mode = data.get("mode")
    with lock:
        _cleanup()
        game = seat = None
        if mode == "resume":
            game = games.get(str(data.get("code") or "").upper())
            if game:
                token = str(data.get("token") or "")
                seat = next((s for s in SEATS
                             if token and game.tokens[s] == token), None)
            if not seat:
                emit("error", {"message": "Session expired — create or join a game."})
                return
        elif mode == "create":
            game = Game(code=_new_code())
            games[game.code] = game
            game.tokens["white"] = _new_token()
            seat = "white"
        elif mode == "join":
            code = str(data.get("code") or "").strip().upper()
            game = games.get(code)
            if game is None:
                emit("error", {"message": f"Game “{code}” not found."})
                return
            for s in ("black", "white"):
                if game.seats[s] is None and game.tokens[s] == "":
                    seat = s
                    game.tokens[s] = _new_token()
                    break
        else:
            emit("error", {"message": "Unknown join mode."})
            return

        _detach(sid)
        if seat:
            game.seats[seat] = sid
            game.names[seat] = name
        else:
            game.spectators.add(sid)
        game.touched = time.time()
        sessions[sid] = {"code": game.code, "seat": seat}
        payload = state_payload(game)
        token = game.tokens[seat] if seat else ""

    join_room(game.code)
    emit("joined", {"code": game.code, "seat": seat,
                    "token": token, "state": payload})
    socketio.emit("state", payload, to=game.code)  # tell the others
    notice(game, (f"{name} joined as {seat}." if seat
                  else f"{name} joined as a spectator."))


@socketio.on("move")
def on_move(data: dict | None) -> None:
    sid = request.sid
    uci = str((data or {}).get("uci") or "")
    with lock:
        s = sessions.get(sid)
        game = games.get(s["code"]) if s else None
        if not s or not game or not s["seat"] or game.seats.get(s["seat"]) != sid:
            emit("error", {"message": "You are not a player in this game."})
            return
        seat = s["seat"]
        if status_of(game)["game_over"]:
            emit("error", {"message": "The game is already over."})
            return
        if game.board.turn != (seat == "white"):
            emit("error", {"message": "It is not your turn."})
            return
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            emit("error", {"message": "Malformed move."})
            return
        if move not in game.board.legal_moves:
            emit("error", {"message": "Illegal move."})
            return

        captured = _victim(game.board, move)
        san = game.board.san(move)
        game.board.push(move)
        if captured:
            game.captured[seat].append(captured)
        game.sans.append(san)
        game.last = {"from": chess.square_name(move.from_square),
                     "to": chess.square_name(move.to_square)}
        game.touched = time.time()
        payload = state_payload(game)
    socketio.emit("state", payload, to=game.code)


@socketio.on("resign")
def on_resign() -> None:
    sid = request.sid
    with lock:
        s = sessions.get(sid)
        game = games.get(s["code"]) if s else None
        if not s or not game or not s["seat"] or status_of(game)["game_over"]:
            return
        loser = s["seat"]
        game.outcome = {"result": "0-1" if loser == "white" else "1-0",
                        "reason": "resignation"}
        game.touched = time.time()
        name = game.names[loser]
    notice(game, f"{name} resigned — {_other(loser)} wins.")
    broadcast_state(game)


@socketio.on("rematch")
def on_rematch() -> None:
    sid = request.sid
    with lock:
        s = sessions.get(sid)
        game = games.get(s["code"]) if s else None
        if not s or not game or not status_of(game)["game_over"]:
            return
        game.board = chess.Board()
        game.sans = []
        game.captured = {"white": [], "black": []}
        game.last = None
        game.outcome = None
        for attr in ("seats", "names", "tokens"):  # swap colors
            setattr(game, attr, {_other(k): v for k, v in
                                 getattr(game, attr).items()})
        seat_updates = []
        for other_sid, other_s in sessions.items():
            if other_s.get("code") == game.code and other_s.get("seat"):
                other_s["seat"] = _other(other_s["seat"])
                seat_updates.append((other_sid, other_s["seat"]))
        for seat in SEATS:  # a dropped player's seat opens to anyone
            if game.seats[seat] is None:
                game.tokens[seat] = ""
        game.touched = time.time()
    for other_sid, new_seat in seat_updates:
        socketio.emit("seat", {"seat": new_seat}, to=other_sid)
    notice(game, "Rematch! Colors swapped.")
    broadcast_state(game)


@socketio.on("leave")
def on_leave() -> None:
    sid = request.sid
    with lock:
        s = sessions.get(sid)
        if not s:
            return
        game = games.get(s["code"])
        _detach(sid)
        if game and _online(game):
            payload, code, notify = state_payload(game), game.code, True
        else:
            notify = False

    leave_room(s["code"])
    emit("left")
    if notify:
        socketio.emit("state", payload, to=code)
        socketio.emit("notice", {"message": "A player left."}, to=code)


@socketio.on("disconnect")
def on_disconnect() -> None:
    sid = request.sid
    with lock:
        s = sessions.get(sid)
        if not s:
            return
        game = games.get(s["code"])
        msg = payload = code = None
        if game and s["seat"] and game.seats.get(s["seat"]) == sid:
            game.seats[s["seat"]] = None
            if _online(game):
                msg = f"{game.names[s['seat']]} lost connection."
                payload, code = state_payload(game), game.code
        else:
            _detach(sid)
    if payload is not None:
        socketio.emit("state", payload, to=code)
        socketio.emit("notice", {"message": msg}, to=code)


def local_ip() -> str:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


if __name__ == "__main__":
    print(f"Chess server → http://localhost:{PORT}  (others: http://{local_ip()}:{PORT})")
    socketio.run(app, host=HOST, port=PORT, allow_unsafe_werkzeug=True)
