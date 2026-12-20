#!/usr/bin/env python3
"""Issue-driven Tic-Tac-Toe for a GitHub profile README.

A visitor plays X by opening an issue whose title is `ttt|move|<0-8>`
(the README links do this for them). The bot answers as O right away.
Game state lives in scripts/tictactoe.json, and the README section between
the TTT markers is regenerated after every move.

Inputs come from environment variables set by the workflow. The issue title
and author are untrusted, so both are validated with strict patterns before use.
"""
import json
import os
import random
import re
import sys
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_FILE = os.path.join(ROOT, "scripts", "tictactoe.json")
README_FILE = os.path.join(ROOT, "README.md")
REPLY_FILE = os.environ.get("REPLY_FILE", "/tmp/ttt-reply.md")
REPO = os.environ.get("REPO", "zairil75/zairil75")
OWNER = REPO.split("/")[0]

START = "<!-- TTT:START -->"
END = "<!-- TTT:END -->"
LINES = [(0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6),
         (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6)]
TITLE_RE = re.compile(r"^ttt\|(?:move\|([0-8])|new)$")
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})(?:\[bot\])?$")
BOT_SKILL = 0.8  # chance the bot plays the perfect move instead of a random one
EMOJI = {"X": "❌", "O": "⭕", "": "⬜"}


def cell_name(i):
    return f"{'ABC'[i % 3]}{i // 3 + 1}"


def winner(board):
    for a, b, c in LINES:
        if board[a] and board[a] == board[b] == board[c]:
            return board[a]
    return "draw" if all(board) else None


def minimax(board, player):
    """Return (score, move) from O's point of view: +1 O wins, -1 X wins."""
    result = winner(board)
    if result == "O":
        return 1, None
    if result == "X":
        return -1, None
    if result == "draw":
        return 0, None
    best = None
    for i in [i for i, v in enumerate(board) if not v]:
        board[i] = player
        score, _ = minimax(board, "X" if player == "O" else "O")
        board[i] = ""
        if best is None or (player == "O" and score > best[0]) or (player == "X" and score < best[0]):
            best = (score, i)
    return best


def bot_move(board, rng):
    empty = [i for i, v in enumerate(board) if not v]
    for i in empty:  # always take a win that is on the table
        board[i] = "O"
        won = winner(board) == "O"
        board[i] = ""
        if won:
            return i
    if rng.random() < BOT_SKILL:
        return minimax(board, "O")[1]
    return rng.choice(empty)


def new_state():
    return {
        "board": [""] * 9,
        "moves": 0,
        "players": [],
        "stats": {"games": 0, "human_wins": 0, "bot_wins": 0, "draws": 0},
        "leaderboard": {},
        "recent": [],
        "last_game": None,
    }


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return new_state()


def issue_link(title, label):
    body = "Just press Create. The bot replies in about a minute."
    query = urllib.parse.urlencode({"title": title, "body": body}, quote_via=urllib.parse.quote)
    return f'<a href="https://github.com/{REPO}/issues/new?{query}" title="{label}">'


def tile(value, i, clickable):
    name = {"X": "x", "O": "o", "": "empty"}[value]
    img = f'<img src="assets/ttt/{name}.svg" width="72" alt="{cell_name(i)}">'
    if clickable and not value:
        return issue_link(f"ttt|move|{i}", f"Play {cell_name(i)}") + img + "</a>"
    return img


def emoji_board(board):
    rows = []
    for r in range(3):
        rows.append("".join(EMOJI[board[r * 3 + c]] for c in range(3)))
    return "\n".join(rows)


def render(state):
    board = state["board"]
    s = state["stats"]
    out = [START, '<div align="center">', ""]
    if state["moves"] == 0:
        out.append("**A fresh board. You play ❌ and go first — click any square.**")
    else:
        out.append("**Game in progress. Your move — click an empty square.**")
    out += ["", "<table>"]
    for r in range(3):
        cells = "".join(f"<td>{tile(board[r * 3 + c], r * 3 + c, True)}</td>" for c in range(3))
        out.append(f"<tr>{cells}</tr>")
    out += ["</table>", ""]
    last = state.get("last_game")
    if last:
        out.append(f"<sub>Last game: {last}</sub>")
        out.append("")
    out.append(
        f"<sub>🎮 {s['games']} games played · 🧑 humans won {s['human_wins']} · "
        f"🤖 bot won {s['bot_wins']} · 🤝 {s['draws']} draws</sub>"
    )
    out += ["", "</div>", ""]
    if state["recent"]:
        out += ["<details><summary><b>Recent moves</b></summary>", "",
                "| Player | Move | Bot reply |", "|:--|:--:|:--:|"]
        for m in state["recent"][:6]:
            out.append(f"| [@{m['player']}](https://github.com/{m['player']}) | ❌ {m['move']} | {m['reply']} |")
        out += ["", "</details>", ""]
    top = sorted(state["leaderboard"].items(), key=lambda kv: (-kv[1], kv[0]))[:5]
    if top:
        out += ["<details><summary><b>🏆 Hall of fame</b></summary>", "",
                "| Player | Wins vs bot |", "|:--|:--:|"]
        for login, wins in top:
            out.append(f"| [@{login}](https://github.com/{login}) | {wins} |")
        out += ["", "</details>", ""]
    out.append(END)
    return "\n".join(out)


def update_readme(state):
    with open(README_FILE, encoding="utf-8") as f:
        text = f.read()
    pattern = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
    if not pattern.search(text):
        sys.exit("README is missing the TTT markers")
    text = pattern.sub(lambda _: render(state), text)
    with open(README_FILE, "w", encoding="utf-8") as f:
        f.write(text)


def finish_game(state, result, player):
    s = state["stats"]
    s["games"] += 1
    if result == "X":
        s["human_wins"] += 1
        state["leaderboard"][player] = state["leaderboard"].get(player, 0) + 1
        state["last_game"] = f"🎉 [@{player}](https://github.com/{player}) beat the bot!"
    elif result == "O":
        s["bot_wins"] += 1
        state["last_game"] = f"🤖 the bot won against [@{player}](https://github.com/{player})."
    else:
        s["draws"] += 1
        state["last_game"] = f"🤝 [@{player}](https://github.com/{player}) and the bot drew."
    final = list(state["board"])
    state["board"] = [""] * 9
    state["moves"] = 0
    state["players"] = []
    return final


def main():
    if "--render" in sys.argv:  # redraw the board without playing (first run, manual runs)
        update_readme(load_state())
        return
    title = os.environ.get("ISSUE_TITLE", "").strip()
    login = os.environ.get("ISSUE_AUTHOR", "").strip()
    match = TITLE_RE.match(title)
    if not match:  # leave the game untouched, just explain
        with open(REPLY_FILE, "w", encoding="utf-8") as f:
            f.write("🤔 I couldn't read that move. Use the board on the profile to play: "
                    f"https://github.com/{OWNER}\n")
        return
    if not LOGIN_RE.match(login):
        login = "ghost"
    profile = f"https://github.com/{OWNER}"
    state = load_state()
    rng = random.Random()
    reply = []

    if match.group(1) is None:  # ttt|new
        if state["moves"] == 0:
            reply.append("The board is already fresh — head back and make the first move!")
        else:
            state["board"] = [""] * 9
            state["moves"] = 0
            state["players"] = []
            reply.append("🧹 Board cleared. A new game is ready for you.")
    else:
        i = int(match.group(1))
        board = state["board"]
        if board[i]:
            reply.append(f"Square **{cell_name(i)}** was already taken — someone moved just before you. "
                         "Here is the current board:")
            reply += ["", emoji_board(board)]
        else:
            board[i] = "X"
            state["moves"] += 1
            if login not in state["players"]:
                state["players"].append(login)
            reply.append(f"@{login} played ❌ on **{cell_name(i)}**.")
            bot_text = "—"
            result = winner(board)
            if result is None:
                j = bot_move(board, rng)
                board[j] = "O"
                state["moves"] += 1
                bot_text = f"⭕ {cell_name(j)}"
                reply.append(f"🤖 The bot answered ⭕ on **{cell_name(j)}**.")
                result = winner(board)
            state["recent"].insert(0, {"player": login, "move": cell_name(i), "reply": bot_text})
            state["recent"] = state["recent"][:10]
            if result:
                final = finish_game(state, result, login)
                reply += ["", emoji_board(final), ""]
                reply.append({"X": "## 🎉 You won! Your name is on the Hall of fame.",
                              "O": "## 🤖 The bot wins this one. Rematch?",
                              "draw": "## 🤝 It's a draw!"}[result])
                reply.append("A new board is already waiting.")
            else:
                reply += ["", emoji_board(board)]
    reply += ["", f"👉 [Back to the profile to keep playing]({profile})"]

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
        f.write("\n")
    update_readme(state)
    with open(REPLY_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(reply) + "\n")


if __name__ == "__main__":
    main()
