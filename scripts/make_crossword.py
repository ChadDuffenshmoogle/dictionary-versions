"""Tries to make today's Unicyclist mini crossword and adds it to site/crosswords.json.

How it works, in plain words:
  1. Builds a word list from site/stats.json (made by generate_stats.py just before this runs).
     Each answer is an entry's letters only (A-Z), and its clue is the entry's first definition.
  2. Tries to build a square grid (any size from 3x3 up to 10x10) with black squares, where every letter is part
     of both an across word and a down word, like a real newspaper mini.
  3. It keeps trying random grids until time runs out. The dictionary has few short words, so
     on many days nothing fits, and then there is simply no puzzle for that day.
  4. Words added to the dictionary since the last run are tried FIRST (in every slot of the right
     length, and grid sizes that can hold them go first). The archive remembers which answers
     existed at the last run ("seen_answers"), so "new" means new since then.
  5. If a puzzle was made, it is added to the archive under today's date (Central time).
     If today already has a puzzle, nothing changes, so running this many times a day is safe.

The archive is saved locally (so this deploy includes it) and, when ZOOG_WRITE_TOKEN is set,
also committed to the repo with "[skip ci]" so the commit does not start another deploy.

The workflow runs it only on the daily schedule (06:10 UTC, just after midnight CT).
The bot checks for a new puzzle at 6 AM CT and announces it in Discord.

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
TIME_BUDGET_SECONDS = 90          # total time allowed for all tries
CLASSIC_SIZES = [3, 4, 5, 6, 7, 8, 9, 10]   # any square size from 3x3 to 10x10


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
    blocks = rand.randint(0, max(1, (n * n) // 3))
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


def fill_classic(cells, words_by_len, rand, deadline, new_words=frozenset()):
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
        best_options.sort(key=lambda w: w not in new_words)   # newly added words first, the rest stay shuffled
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


def try_classic(words, rand, deadline, new_words=frozenset()):
    words_by_len = {}
    for w in words:
        words_by_len.setdefault(len(w), []).append(w)
    sizes = CLASSIC_SIZES[:]
    rand.shuffle(sizes)
    new_lengths = {len(w) for w in new_words}
    sizes.sort(key=lambda n: not any(L <= n for L in new_lengths))   # sizes that can fit a new word first
    while time.time() < deadline:
        for n in sizes:
            pattern = None
            for _ in range(2000):
                pattern = random_pattern(n, rand)
                if pattern:
                    break
            if not pattern:
                continue
            grid = fill_classic(pattern, words_by_len, rand, min(deadline, time.time() + 3), new_words)
            if grid:
                return grid
            if time.time() > deadline:
                return None
    return None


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


def save_to_repo(text, sha, day, message=None):
    token = os.environ.get("ZOOG_WRITE_TOKEN")
    if not token:
        print("No ZOOG_WRITE_TOKEN, so the archive was only saved for this deploy.")
        return
    body = {"message": f"{message or 'Add mini crossword'} for {day} [skip ci]",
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
    with open(STATS_PATH, encoding="utf-8") as f:
        words = build_word_list(json.load(f))
    seen_before = set(archive.get("seen_answers", []))
    new_words = frozenset(w for w in words if w not in seen_before) if seen_before else frozenset()
    archive["seen_answers"] = sorted(words)          # next run counts words after this one as new
    list_changed = set(words) != seen_before
    if any(p["id"] == day for p in archive["puzzles"]):
        print(f"{day} already has a puzzle.")
        text = write_local(archive)
        if list_changed:
            save_to_repo(text, sha, day, "Update crossword word memory")
        return
    if new_words:
        print("New since last run, tried first:", ", ".join(sorted(new_words)))
    used_before = {e["answer"] for p in archive["puzzles"][-30:] for e in p["across"] + p["down"]}
    fresh = {w: v for w, v in words.items() if w not in used_before}   # avoid repeating recent answers
    rand = random.Random(day)
    start = time.time()

    style, grid = "classic", try_classic(list(fresh), rand, start + TIME_BUDGET_SECONDS, new_words)
    numbered = number_grid(grid, words) if grid else None
    if not numbered:
        print(f"Could not make a crossword for {day}.")
        text = write_local(archive)
        if list_changed:
            save_to_repo(text, sha, day, "Update crossword word memory")   # so tomorrow knows what's new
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
