"""Tries to make today's Unicyclist mini crossword and adds it to site/crosswords.json.

How it works, in plain words:
  1. Builds a word list from site/stats.json (made by generate_stats.py just before this runs).
     Each answer is an entry's letters only (A-Z), and its clue is the entry's first definition.
  2. First tries a "classic" grid: a square (4x4 up to 7x7) with black squares, where every
     letter is part of both an across word and a down word, like a real newspaper mini.
     The dictionary has few short words, so this rarely works yet; it gets a quarter of the time.
  3. If no classic grid works, it tries a "criss-cross" grid instead: words laid out so each one
     crosses at least one other, with empty space around them (like a word-search-style crossword).
  4. If a puzzle was made, it is added to the archive under today's date (Central time).
     If today already has a puzzle, nothing changes, so running this many times a day is safe.

The archive is saved locally (so this deploy includes it) and, when ZOOG_WRITE_TOKEN is set,
also committed to the repo with "[skip ci]" so the commit does not start another deploy.

Run it with:  python scripts/make_crossword.py
"""

import base64
import json
import os
import random
import re
import sys
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

CENTRAL = ZoneInfo("America/Chicago")
STATS_PATH = "site/stats.json"
ARCHIVE_PATH = "site/crosswords.json"
API_ROOT = "https://api.github.com/repos/ChadDuffenshmoogle/dictionary-versions"
BRANCH = "main"

BLOCK = "#"
TIME_BUDGET_SECONDS = 40          # total time allowed for all tries
CLASSIC_SIZES = [4, 5, 6, 7]
MIN_CRISSCROSS_WORDS = 7
CRISSCROSS_SIZES = [7, 8, 9]   # the criss-cross box is up to this many squares wide and tall


# ---------- word list ----------

def build_word_list(stats):
    """Returns {answer: {"term": ..., "clue": ...}} for every usable entry.

    An entry is usable when its spelling is only letters, spaces, hyphens and apostrophes,
    its answer is 3 to 12 letters, and it has a definition. Alternate spellings
    ("a / b") are tried one by one. If two entries give the same answer, the first one wins.
    """
    words = {}
    for row in stats.get("definitions_by_length_asc", []):
        clue = first_definition(row)
        if not clue:
            continue
        for spelling in re.split(r"\s+/\s+", row["term"]):
            if not re.fullmatch(r"[A-Za-z' -]+", spelling):
                continue
            answer = re.sub(r"[^A-Za-z]", "", spelling).upper()
            if 3 <= len(answer) <= 12 and answer not in words:
                words[answer] = {"term": row["term"], "clue": hide_answer(clue, spelling)}
    return words


def first_definition(row):
    for sense in row.get("senses") or []:
        for d in sense.get("defs") or []:
            text = (d.get("text") or "").strip()
            if text and not text.startswith("(definition not parsed"):
                return text
    return ""


def hide_answer(clue, spelling):
    """Swaps the answer for ___ if the definition happens to contain it."""
    return re.sub(re.escape(spelling), "___", clue, flags=re.IGNORECASE)


# ---------- classic grid ----------

def runs(cells, rows, cols):
    """Finds every across and down run of 2+ open squares. Returns lists of (row, col) spots."""
    found = []
    for r in range(rows):
        c = 0
        while c < cols:
            if cells[r][c] != BLOCK:
                start = c
                while c < cols and cells[r][c] != BLOCK:
                    c += 1
                if c - start >= 2:
                    found.append(("across", [(r, k) for k in range(start, c)]))
            else:
                c += 1
    for c in range(cols):
        r = 0
        while r < rows:
            if cells[r][c] != BLOCK:
                start = r
                while r < rows and cells[r][c] != BLOCK:
                    r += 1
                if r - start >= 2:
                    found.append(("down", [(k, c) for k in range(start, r)]))
            else:
                r += 1
    return found


def random_pattern(n, rand):
    """Makes an n x n grid of black and open squares that is the same when turned upside down.

    It is only kept if every open square sits in an across word AND a down word of 3+ letters.
    Returns the grid, or None if this random try did not meet that rule.
    """
    cells = [["." for _ in range(n)] for _ in range(n)]
    blocks = rand.randint(0, max(1, (n * n) // 5))
    for _ in range(blocks):
        r, c = rand.randrange(n), rand.randrange(n)
        cells[r][c] = BLOCK
        cells[n - 1 - r][n - 1 - c] = BLOCK      # matching square on the opposite side
    across = [[False] * n for _ in range(n)]
    down = [[False] * n for _ in range(n)]
    for direction, spots in runs(cells, n, n):
        if len(spots) < 3:
            return None
        for r, c in spots:
            (across if direction == "across" else down)[r][c] = True
    for r in range(n):
        for c in range(n):
            if cells[r][c] != BLOCK and not (across[r][c] and down[r][c]):
                return None
    return cells


def fill_classic(cells, words_by_len, rand, deadline):
    """Fills the open squares with dictionary words so every across and down word is real.

    It always works on the word slot with the fewest possible answers first, and backs up
    (undoes its last choice) when it gets stuck. Gives up when time runs out.
    """
    n = len(cells)
    slots = [(d, spots) for d, spots in runs(cells, n, n)]
    grid = [row[:] for row in cells]
    used = set()

    def pattern(spots):
        return "".join(grid[r][c] if grid[r][c] not in (".", BLOCK) else "." for r, c in spots)

    def candidates(spots):
        pat = re.compile(pattern(spots))
        return [w for w in words_by_len.get(len(spots), []) if w not in used and pat.fullmatch(w)]

    def solve():
        if time.time() > deadline:
            return False
        open_slots = [s for s in slots if "." in pattern(s[1])]
        if not open_slots:
            return True
        best, best_options = None, None
        for slot in open_slots:
            options = candidates(slot[1])
            if not options:
                return False
            if best_options is None or len(options) < len(best_options):
                best, best_options = slot, options
        rand.shuffle(best_options)
        for word in best_options[:60]:
            saved = [grid[r][c] for r, c in best[1]]
            for (r, c), ch in zip(best[1], word):
                grid[r][c] = ch
            used.add(word)
            # Every finished crossing word must be real too.
            ok = all(pattern(s[1]) in words_by_len_set or "." in pattern(s[1]) for s in slots)
            if ok and solve():
                return True
            used.discard(word)
            for (r, c), ch in zip(best[1], saved):
                grid[r][c] = ch
        return False

    words_by_len_set = {w for ws in words_by_len.values() for w in ws}
    return grid if solve() else None


def try_classic(words, rand, deadline):
    words_by_len = {}
    for w in words:
        words_by_len.setdefault(len(w), []).append(w)
    sizes = CLASSIC_SIZES[:]
    rand.shuffle(sizes)
    while time.time() < deadline:
        for n in sizes:
            pattern = None
            for _ in range(2000):
                pattern = random_pattern(n, rand)
                if pattern:
                    break
            if not pattern:
                continue
            grid = fill_classic(pattern, words_by_len, rand, min(deadline, time.time() + 3))
            if grid:
                return grid
            if time.time() > deadline:
                return None
    return None


# ---------- criss-cross grid ----------

def try_crisscross(words, rand, deadline):
    """Lays words out so each new one crosses a letter already on the board.

    A word can only go where its squares are empty or already hold the same letter,
    where the squares just before and after it are empty, and where it does not touch
    other words side by side (except at the crossing). Keeps the best layout found.
    """
    pool = [w for w in words if 3 <= len(w) <= 9]
    best = None
    # Each day gets one box size (so puzzles vary in size from day to day).
    # If that size has not worked by halfway through the time, the biggest size is used instead.
    day_size = rand.choice(CRISSCROSS_SIZES)
    halfway = time.time() + (deadline - time.time()) / 2
    while time.time() < deadline:
        size = day_size if (best or time.time() < halfway) else max(CRISSCROSS_SIZES)
        sample = rand.sample(pool, min(400, len(pool)))
        starters = [w for w in sample if len(w) >= size - 2 and len(w) <= size]
        if not starters:
            continue
        board, placed = {}, []
        first = starters[0]
        place(board, placed, first, size // 2, (size - len(first)) // 2, "across")
        for w in sample:
            if w == first:
                continue
            spot = find_spot(board, w, size, rand)
            if spot:
                place(board, placed, w, *spot)
        rows = [r for r, _ in board]
        cols = [c for _, c in board]
        height, width = max(rows) - min(rows) + 1, max(cols) - min(cols) + 1
        # Prefer more words packed into a smaller, squarer box.
        score = len(placed) * 10 - abs(height - width) * 3 - (height * width) / 10
        if len(placed) >= MIN_CRISSCROSS_WORDS and (not best or score > best[0]):
            best = (score, dict(board))
    if not best:
        return None
    board = best[1]
    top, left = min(r for r, _ in board), min(c for _, c in board)
    height = max(r for r, _ in board) - top + 1
    width = max(c for _, c in board) - left + 1
    grid = [[BLOCK] * width for _ in range(height)]
    for (r, c), ch in board.items():
        grid[r - top][c - left] = ch
    return grid


def place(board, placed, word, r, c, direction):
    dr, dc = (0, 1) if direction == "across" else (1, 0)
    for i, ch in enumerate(word):
        board[(r + dr * i, c + dc * i)] = ch
    placed.append((word, r, c, direction))


def find_spot(board, word, size, rand):
    spots = list(board.items())
    rand.shuffle(spots)
    for (r, c), ch in spots:
        for i, wch in enumerate(word):
            if wch != ch:
                continue
            for direction in ("across", "down"):
                dr, dc = (0, 1) if direction == "across" else (1, 0)
                sr, sc = r - dr * i, c - dc * i
                if fits(board, word, sr, sc, dr, dc, size):
                    return sr, sc, direction
    return None


def fits(board, word, r, c, dr, dc, size):
    end_r, end_c = r + dr * (len(word) - 1), c + dc * (len(word) - 1)
    if min(r, c) < 0 or max(end_r, end_c) >= size:
        return False
    if (r - dr, c - dc) in board or (end_r + dr, end_c + dc) in board:
        return False
    crossings = 0
    for i, ch in enumerate(word):
        pos = (r + dr * i, c + dc * i)
        if pos in board:
            if board[pos] != ch:
                return False
            crossings += 1
            continue
        # Side squares must be empty so the new word does not form nonsense letter pairs.
        side1 = (pos[0] + dc, pos[1] + dr)
        side2 = (pos[0] - dc, pos[1] - dr)
        if side1 in board or side2 in board:
            return False
    return 0 < crossings < len(word)


# ---------- numbering and saving ----------

def number_grid(grid, words):
    """Gives each word start a number (left to right, top to bottom) and lists the clues."""
    rows, cols = len(grid), len(grid[0])
    open_sq = lambda r, c: 0 <= r < rows and 0 <= c < cols and grid[r][c] != BLOCK
    across, down, num = [], [], 0
    for r in range(rows):
        for c in range(cols):
            if not open_sq(r, c):
                continue
            starts_across = not open_sq(r, c - 1) and open_sq(r, c + 1)
            starts_down = not open_sq(r - 1, c) and open_sq(r + 1, c)
            if not (starts_across or starts_down):
                continue
            num += 1
            for starts, dr, dc, out in ((starts_across, 0, 1, across), (starts_down, 1, 0, down)):
                if not starts:
                    continue
                answer, rr, cc = "", r, c
                while open_sq(rr, cc):
                    answer += grid[rr][cc]
                    rr, cc = rr + dr, cc + dc
                info = words.get(answer)
                if not info:
                    return None
                out.append({"num": num, "row": r, "col": c, "answer": answer,
                            "clue": info["clue"], "term": info["term"]})
    return across, down


def save_to_repo(text, sha, day):
    token = os.environ.get("ZOOG_WRITE_TOKEN")
    if not token:
        print("No ZOOG_WRITE_TOKEN, so the archive was only saved for this deploy.")
        return
    body = {"message": f"Add mini crossword for {day} [skip ci]",
            "content": base64.b64encode(text.encode("utf-8")).decode("ascii"), "branch": BRANCH}
    if sha:
        body["sha"] = sha
    resp = requests.put(f"{API_ROOT}/contents/{ARCHIVE_PATH}",
                        headers={"Authorization": f"token {token}", "Accept": "application/vnd.github+json"},
                        json=body, timeout=30)
    print("Saved archive to repo:", resp.status_code)


def load_repo_archive():
    """Reads the archive from the repo (newest copy) and its sha, falling back to the local file."""
    token = os.environ.get("ZOOG_WRITE_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        resp = requests.get(f"{API_ROOT}/contents/{ARCHIVE_PATH}", params={"ref": BRANCH},
                            headers={"Authorization": f"token {token}"}, timeout=30)
        if resp.status_code == 200:
            info = resp.json()
            return json.loads(base64.b64decode(info["content"]).decode("utf-8")), info["sha"]
    if os.path.exists(ARCHIVE_PATH):
        with open(ARCHIVE_PATH, encoding="utf-8") as f:
            return json.load(f), None
    return {"puzzles": []}, None


def main():
    day = datetime.now(CENTRAL).strftime("%Y-%m-%d")
    archive, sha = load_repo_archive()
    if any(p["id"] == day for p in archive["puzzles"]):
        print(f"{day} already has a puzzle.")
        write_local(archive)
        return

    with open(STATS_PATH, encoding="utf-8") as f:
        words = build_word_list(json.load(f))
    used_before = {e["answer"] for p in archive["puzzles"][-30:] for e in p["across"] + p["down"]}
    fresh = {w: v for w, v in words.items() if w not in used_before}   # avoid repeating recent answers
    rand = random.Random(day)
    start = time.time()

    style, grid = "classic", try_classic(list(fresh), rand, start + TIME_BUDGET_SECONDS * 0.25)
    if not grid:
        style, grid = "criss-cross", try_crisscross(list(fresh), rand, start + TIME_BUDGET_SECONDS)
    numbered = number_grid(grid, words) if grid else None
    if not numbered:
        print(f"Could not make a crossword for {day}.")
        write_local(archive)
        return

    across, down = numbered
    archive["puzzles"].append({"id": day, "style": style, "rows": len(grid), "cols": len(grid[0]),
                               "grid": ["".join(row) for row in grid], "across": across, "down": down})
    text = write_local(archive)
    print(f"Made a {len(grid)}x{len(grid[0])} {style} crossword for {day} with {len(across) + len(down)} words.")
    save_to_repo(text, sha, day)


def write_local(archive):
    text = json.dumps(archive, ensure_ascii=False, indent=1) + "\n"
    with open(ARCHIVE_PATH, "w", encoding="utf-8") as f:
        f.write(text)
    return text


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        # A crossword failure should never stop the rest of the site from deploying.
        print(f"Crossword step failed: {e}", file=sys.stderr)
