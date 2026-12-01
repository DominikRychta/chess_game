"""Headless e2e: two Socket.IO clients play a real game against the server."""
import socket
import subprocess
import sys
import time

import socketio

URL = "http://127.0.0.1:5000"
FAILS = []


def check(label, cond):
    print(("  ok  " if cond else " FAIL ") + label)
    if not cond:
        FAILS.append(label)


class TestClient:
    def __init__(self, name):
        self.sio = socketio.Client(reconnection=False)
        self.name = name
        self.state = None
        self.joined = None
        self.errors = []
        self.notices = []
        self.seats = []
        s = self.sio

        @s.on("state")
        def _(d): self.state = d

        @s.on("joined")
        def _(d): self.joined = d

        @s.on("error")
        def _(d): self.errors.append(d["message"])

        @s.on("notice")
        def _(d): self.notices.append(d["message"])

        @s.on("seat")
        def _(d): self.seats.append(d["seat"])

    def connect(self):
        self.sio.connect(URL)

    def wait(self, pred, what, timeout=6.0):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if pred():
                return
            time.sleep(0.02)
        raise AssertionError(f"timeout waiting for {what}")

    def join(self, **kw):
        self.joined = None
        self.sio.emit("join", {"name": self.name, **kw})
        self.wait(lambda: self.joined is not None, "joined event")
        return self.joined

    def move(self, uci):
        self.sio.emit("move", {"uci": uci})

    def n_moves(self):
        return len(self.state["moves"]) if self.state else -1


def main():
    # -------------------------------------------------- game 1: full play
    print("game 1 — fool's mate, turn & legality enforcement")
    a, b, c = TestClient("Alice"), TestClient("Bob"), TestClient("Carol")
    a.connect()
    j = a.join(mode="create")
    code = j["code"]
    check("creator gets white seat + token", j["seat"] == "white" and j["token"])

    b.connect()
    j = b.join(mode="join", code=code)
    check("joiner gets black seat", j["seat"] == "black")

    c.connect()
    j = c.join(mode="join", code=code)
    check("third player becomes spectator", j["seat"] is None)
    b.wait(lambda: b.state and b.state["spectators"] == 1, "spectator count")

    # wrong turn
    n_err = len(b.errors)
    b.move("e7e5")
    b.wait(lambda: len(b.errors) > n_err, "'not your turn' error")
    check("out-of-turn move rejected", "not your turn" in b.errors[-1].lower())

    # illegal move
    n_err = len(a.errors)
    a.move("e7e4")
    a.wait(lambda: len(a.errors) > n_err, "illegal error")
    check("illegal move rejected", "illegal" in a.errors[-1].lower())

    # fool's mate in UCI: f2f3 e7e5 g2g4 d8h4#
    for ply, (uci, cli) in enumerate(
            [("f2f3", a), ("e7e5", b), ("g2g4", a), ("d8h4", b)], start=1):
        n = cli.n_moves()
        cli.move(uci)
        a.wait(lambda: a.n_moves() >= ply, f"move {ply} broadcast")
        b.wait(lambda: b.n_moves() >= ply, f"move {ply} broadcast (b)")
    check("SAN move list correct", a.state["moves"] == ["f3", "e5", "g4", "Qh4#"])
    check("checkmate detected for both",
          a.state["status"]["game_over"] and b.state["status"]["game_over"])
    check("result 0-1 via checkmate",
          a.state["status"]["result"] == "0-1"
          and a.state["status"]["reason"] == "checkmate")
    check("last move tracked", a.state["last"] == {"from": "d8", "to": "h4"})
    check("legal map empty after mate", a.state["legal"] == {})

    # --------------------------------------------- game 2: resign/rematch
    print("game 2 — resign, rematch, color swap")
    a.sio.emit("leave"); b.sio.emit("leave"); c.sio.emit("leave")
    time.sleep(0.2)
    j = a.join(mode="create")
    code2 = j["code"]
    j = b.join(mode="join", code=code2)
    b.wait(lambda: b.state, "initial state")
    a.sio.emit("resign")
    b.wait(lambda: b.state and b.state["status"]["game_over"], "resignation")
    check("resignation ends game 0-1",
          b.state["status"]["result"] == "0-1"
          and b.state["status"]["reason"] == "resignation")
    a.sio.emit("rematch")
    b.wait(lambda: b.state and not b.state["status"]["game_over"]
           and len(b.state["moves"]) == 0, "rematch reset")
    a.wait(lambda: a.state and not a.state["status"]["game_over"], "rematch reset (a)")
    check("board reset after rematch",
          a.state["fen"].startswith("rnbqkbnr/pppppppp"))
    a.wait(lambda: a.seats, "seat event to a")
    b.wait(lambda: b.seats, "seat event to b")
    check("seat swap pushed to each client",
          a.seats[-1] == "black" and b.seats[-1] == "white")
    # after seat swap Bob holds the white pieces and moves first
    n = b.n_moves()
    b.move("e2e4")
    a.wait(lambda: a.n_moves() >= 1, "rematch move")
    check("swapped seats play on", b.state["moves"] == ["e4"])

    # ------------------------------------------------- game 3: resume seat
    print("game 3 — disconnect + token resume")
    a.sio.emit("leave"); b.sio.emit("leave")
    time.sleep(0.2)
    j = a.join(mode="create")
    code3, token_b = j["code"], None
    j = b.join(mode="join", code=code3)
    token_b = j["token"]
    b.sio.disconnect()          # Bob drops
    a.wait(lambda: a.state and not a.state["players"]["black"]["online"],
           "offline notice")
    check("server marks seat offline", not a.state["players"]["black"]["online"])
    b2 = TestClient("Bob")      # reconnect with saved token
    b2.connect()
    j = b2.join(mode="resume", code=code3, token=token_b)
    check("resume restores black seat", j["seat"] == "black" and j["code"] == code3)
    check("resumed player sees live state", j["state"]["players"]["white"]["online"])
    b2.move("e7e5")           # board is fresh, white to move — must be refused
    b2.wait(lambda: b2.errors, "turn error after resume")
    check("turn enforced after resume", "your turn" in b2.errors[-1].lower())

    for cli in (a, b, c, b2):
        try:
            cli.sio.disconnect()
        except Exception:
            pass
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
