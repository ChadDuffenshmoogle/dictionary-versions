# Related files (what this file needs for certain things):
# - UNICYCLIST DICTIONARY.txt (repo "dictionary-versions", one file updated by the bot's dictionary_manager.py, version vXXXX = word count): read for entry counts and word stats.
# - Zoogliography.txt (same repo, edited by the bot's zoog: / dezoog: commands in main.py and dictionary_manager.py): read for the zoog list, and the predicted, nonsense, English, and rejected sections are written back here (autozoogs and rejected autozoogs are made in this file).
# - 178,691 Scrabble Legal Words.txt (same repo): the Scrabble word list used for legal-word checks, the daily word game lists, and the predicted English word.
# - site/stats.json and site/wordlist/ (one folder up from this script): output files read by the stats page and the word game page.
# - site/token_status.json: when ZOOG_WRITE_TOKEN expires, read by the Discord bot to DM a warning before it does.
# - GitHub Actions workflow (not uploaded): runs this script and provides GITHUB_TOKEN and ZOOG_WRITE_TOKEN.
"""
Generates site/stats.json for the UNICYCLIST DICTIONARY stats page.

Reads:
  - Full commit history of the repo (for the "new words added over time"
    frequency chart -- one commit == one new file == one new word, per
    the existing bot logic in dictionary_manager.py).
  - The single most recent "UNICYCLIST DICTIONARY v*.txt" file (for
    total entries, entries-per-letter, shortest/longest words, and
    shortest/longest definitions).

Requires no secrets for a public repo: GITHUB_TOKEN provided
automatically by GitHub Actions is enough to raise the anonymous rate
limit from 60/hr to 1000/hr.
"""

import base64
import json
import os
import random
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
import unicodedata

CENTRAL = ZoneInfo("America/Chicago")
SCRABBLE_FILE = "178,691 Scrabble Legal Words.txt"
SCRABBLE_SOURCE_URL = "https://github.com/redbo/scrabble/blob/master/dictionary.txt"
SCRABBLE_SOURCE_LABEL = "Scrabble word list source"

def to_central_date(iso_timestamp):
    """GitHub commit timestamps come back in UTC (Z-suffixed). Convert to
    Central time before taking the calendar date, otherwise a commit made
    in the evening Central time lands on the wrong (next) UTC day."""
    dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    return dt.astimezone(CENTRAL).strftime("%Y-%m-%d")


def to_central_datetime_str(iso_timestamp):
    """Human-readable Central time, e.g. 'Sep 2, 2025, 3:45 PM CT'."""
    dt = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
    local = dt.astimezone(CENTRAL)
    return local.strftime("%b %-d, %Y, %-I:%M %p") + " CT"

GITHUB_OWNER = "ChadDuffenshmoogle"
GITHUB_REPO = "dictionary-versions"
GITHUB_BRANCH = "main"
FILE_PREFIX = "UNICYCLIST DICTIONARY"
FILE_EXTENSION = ".txt"
ENTRY_PATTERN = r'^(.+?) \((.+?)\) - (.+)$'

# Everything up through this date is noise (bulk backfill + a week of
# test/delete/reset churn) and gets excluded from both charts entirely.
# Only commits strictly after this date represent real new words. The
# word count as of this date is solved dynamically in main() (see
# "effective_baseline") rather than hardcoded, so it can never drift out
# of sync with the live file's actual total_entries.
BASELINE_DATE = "2025-08-13"

API_ROOT = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}"
RAW_ROOT = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/{GITHUB_BRANCH}"

TOKEN = os.environ.get("GITHUB_TOKEN")
HEADERS = {"Accept": "application/vnd.github+json"}
if TOKEN:
    HEADERS["Authorization"] = f"Bearer {TOKEN}"


# --- Predicted next word, saved into Zoogliography.txt ---------------------
ZOOG_FILE = "Zoogliography.txt"
# Autozoogs come in two kinds, named by where their spelling comes from: Unicyclist (the dictionary)
# or English (the Scrabble list). Each has a default list and a custom list. The bot's !autozoog adds to
# all four. Custom = made with custom letters or a letter overlap other than 4, so the nonsense guess
# (overlap 2) goes in the custom Unicyclist list.
ZOOG_UNICYCLIST_MARKER = "--- Predicted Unicyclist Word ---"
ZOOG_CUSTOM_UNICYCLIST_MARKER = "--- Predicted Custom Unicyclist Word ---"
ZOOG_ENGLISH_MARKER = "--- Predicted English Word ---"
ZOOG_CUSTOM_ENGLISH_MARKER = "--- Predicted Custom English Word ---"
# Made by the bot's !autozoog zoog from the spelling of the other zoogs. This script only keeps them.
ZOOG_METAZOOG_MARKER = "--- Metazoogs ---"
ZOOG_REJECTED_MARKER = "--- Rejected Predictions (too similar to an existing word) ---"
# Last line of the file: remembers which dictionary state the saved predictions
# were made for, so re-running on an unchanged dictionary keeps the same words
# instead of rejecting its own earlier guesses and drifting.
ZOOG_SEED_RE = re.compile(r"^--- Seed: (\[.*\]) ---[ \t]*$", re.M)
# A separate token that is allowed to write to the dictionary repo. It comes
# from a GitHub Actions secret, so it never appears in this file.
ZOOG_TOKEN = os.environ.get("ZOOG_WRITE_TOKEN")


def write_token_status():
    """Saves when ZOOG_WRITE_TOKEN expires to site/token_status.json, so the Discord bot can
    DM a warning before it runs out (the bot can't see GitHub secrets itself).
    GitHub sends the expiry date in a header on every API reply made with a token that has one.
    "expires": "2027-01-15 06:00:00 UTC", or null if the token never expires,
    or "invalid" if GitHub rejected the token (already expired or revoked)."""
    status = {"checked": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "tokens": {}}
    if ZOOG_TOKEN:
        try:
            resp = requests.get("https://api.github.com/repos/ChadDuffenshmoogle/dictionary-versions",
                                headers={"Authorization": f"token {ZOOG_TOKEN}"}, timeout=30)
            expires = "invalid" if resp.status_code == 401 else resp.headers.get("github-authentication-token-expiration")
            status["tokens"]["ZOOG_WRITE_TOKEN"] = expires
        except Exception as e:
            print(f"Could not check ZOOG_WRITE_TOKEN: {e}")
    with open(os.path.join(os.path.dirname(__file__), "..", "site", "token_status.json"), "w") as f:
        json.dump(status, f, indent=2)


def split_spellings(terms):
    """A slash WITH spaces on both sides separates alternate spellings of one
    entry ("aa / ab" is two spellings). A slash without those spaces is part
    of the word ("aa/ab" is one word). The spaces are part of the separator,
    not of either spelling."""
    out = []
    for t in terms:
        seen = set()
        parts = []
        for v in re.split(r"\s+/\s+", t):
            v = v.strip()
            if v and v.lower() not in seen:
                seen.add(v.lower())
                parts.append(v)
        out.extend(parts or [t])
    return out


def _norm_term(s):
    """Lowercase with spaces, hyphens and punctuation removed."""
    return re.sub(r"[\W_]+", "", s.lower())


def _edit_distance(a, b):
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        row = [i]
        for j, cb in enumerate(b, 1):
            row.append(min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = row
    return prev[-1]


def _is_close(w, e):
    """The similarity rule for two already-cleaned words."""
    if e == w:
        return True
    if len(w) >= 5 and len(e) >= 5 and (w in e or e in w):
        return True
    limit = max(1, int(0.25 * max(len(w), len(e))))
    return abs(len(w) - len(e)) <= limit and _edit_distance(w, e) <= limit


def too_similar(word, existing_norm):
    """True if the word is, or nearly is, something already in the dictionary:
    same once punctuation is ignored, one contains the other (5+ letters), or
    only about a quarter of its length apart."""
    w = _norm_term(word)
    if not w:
        return True
    return any(_is_close(w, e) for e in existing_norm)


def _originals(terms):
    """Cleaned spelling -> the spelling as written (the first one wins)."""
    out = {}
    for t in terms:
        out.setdefault(_norm_term(t), t)
    out.pop("", None)
    return out


def closest_match(word, originals):
    """The existing word (as written) that `word` is closest to under the
    similarity rule, or "" if none."""
    w = _norm_term(word)
    hits = [e for e in originals if _is_close(w, e)]
    best = min(hits, key=lambda e: (_edit_distance(w, e), e), default="")
    return originals.get(best, "")


def zoog_sections(text):
    """Split Zoogliography.txt into {section marker: the text under it}.
    Everything above the first marker (the main list) is under ""."""
    markers = {ZOOG_UNICYCLIST_MARKER, ZOOG_CUSTOM_UNICYCLIST_MARKER, ZOOG_ENGLISH_MARKER,
               ZOOG_CUSTOM_ENGLISH_MARKER, ZOOG_METAZOOG_MARKER, ZOOG_REJECTED_MARKER}
    lines = {m: [] for m in ["", *markers]}
    current = ""
    for line in text.split("\n"):
        if line.strip() in markers:
            current = line.strip()
        else:
            lines[current].append(line)
    return {m: "\n".join(l) for m, l in lines.items()}


def parse_zoog_text(text):
    """Split Zoogliography.txt into (main-list words, words from every other
    section: all four autozoog lists, metazoogs and rejected, saved seed info or None)."""
    seed = None
    m = ZOOG_SEED_RE.search(text)
    if m:
        try:
            seed = tuple(json.loads(m.group(1)))
        except Exception:
            seed = None
        text = ZOOG_SEED_RE.sub("", text)
    sections = zoog_sections(text)
    # The dated "ZOOGLIOGRAPHY - <date>" heading line is a title, not a zoog.
    main = [
        l.strip() for l in sections[""].splitlines()
        if l.strip() and not l.startswith("---") and not re.match(r"\s*zoogliography\s*[-\u2013\u2014]", l, re.I)
    ]
    autozoogs = "\n".join(sections[m] for m in (ZOOG_UNICYCLIST_MARKER, ZOOG_CUSTOM_UNICYCLIST_MARKER,
                                                ZOOG_ENGLISH_MARKER, ZOOG_CUSTOM_ENGLISH_MARKER, ZOOG_METAZOOG_MARKER))
    extra = [l.strip() for l in autozoogs.splitlines() if l.strip() and not l.startswith("---")]
    extra += list(parse_rejected(sections[ZOOG_REJECTED_MARKER]))
    return main, extra, seed


def parse_rejected(section_text):
    """The rejected section as {word: word it was too close to}. New lines look
    like 'word | match'; old lines are one comma-separated list (no match)."""
    out = {}
    for l in section_text.splitlines():
        l = l.strip()
        if not l:
            continue
        if " | " in l:
            w, _, m = l.partition(" | ")
            out[w.strip()] = m.strip()
        else:
            for w in l.split(","):
                if w.strip():
                    out[w.strip()] = ""
    return out


def fetch_zoog_state():
    """Everything already in Zoogliography.txt, so new predictions avoid all of
    it. Returns ([], [], None) if it can't be read."""
    try:
        headers = {"Accept": "application/vnd.github+json"}
        if ZOOG_TOKEN:
            headers["Authorization"] = f"Bearer {ZOOG_TOKEN}"
        url = f"{API_ROOT}/contents/{requests.utils.quote(ZOOG_FILE)}"
        resp = requests.get(url, headers=headers, params={"ref": GITHUB_BRANCH}, timeout=30)
        resp.raise_for_status()
        text = base64.b64decode(resp.json()["content"]).decode("utf-8")
        return parse_zoog_text(text)
    except Exception as e:
        print(f"Could not read Zoogliography for similarity check: {e}", file=sys.stderr)
        return [], [], None


def predict_next_word(terms, seed_text, order=4, avoid=(), rejected=None):
    """Guess a new word letter by letter from the spelling of every entry
    (a Markov chain; order = how many letters back it looks, 4 for the normal
    guess and 2 for the looser nonsense guess). The same seed gives the same
    word, so it only changes when the dictionary changes. Pass the terms
    already split into single spellings (see split_spellings)."""
    start, end = "\x02", "\x03"
    existing_norm = list({_norm_term(t) for t in [*terms, *avoid] if _norm_term(t)})
    originals = _originals([*terms, *avoid])  # to show the match as it was written
    table = {}
    for t in terms:
        padded = start * order + t + end
        for i in range(order, len(padded)):
            for o in range(1, order + 1):
                table.setdefault(padded[i - o:i], Counter())[padded[i]] += 1

    rng = random.Random(seed_text)
    # Every run of `order` letters from anywhere inside an entry; a new word
    # begins with one of these, so it need not begin like any entry.
    seed_grams = [t[i:i + order] for t in terms for i in range(len(t) - order + 1)]

    def pick_next(word, max_ctx):
        padded = start * order + word
        for o in range(max_ctx, 0, -1):
            options = table.get(padded[len(padded) - o:])
            if options:
                return rng.choices(list(options), weights=list(options.values()))[0]
        return end

    tried = set()
    # First try with the full letter memory; if every try is rejected, try
    # again with one letter fewer. After that the chains are used up ("").
    for max_ctx in (order, order - 1):
        if max_ctx < 1:
            continue
        for _ in range(5000):
            word = rng.choice(seed_grams) if seed_grams else ""
            while len(word) < 24:
                ch = pick_next(word, max_ctx)
                if ch == end:
                    break
                word += ch
            word = word.strip()
            if 4 <= len(word) < 24 and " / " not in word:
                key = _norm_term(word)
                if key in tried:
                    continue
                tried.add(key)
                if not too_similar(word, existing_norm):
                    return word
                # Only near-misses are remembered; a word identical to an existing
                # entry or zoog is just skipped, not listed as rejected.
                if rejected is not None and _norm_term(word) not in existing_norm:
                    rejected[word] = closest_match(word, originals)  # remembered for the Zoogliography
    return ""


def predict_english_word(real_words, seed_text, order=4, avoid=(), rejected=None):
    """Same idea as predict_next_word, but the letter patterns come from the
    Scrabble word list, so the guess looks like real English. `real_words` is a
    sorted list of lowercase words. Every guess starts the way a real word
    starts. It may not be a real word, one letter away from one, part of one, or
    have a real word of 5+ letters inside it (these are skipped silently). It
    must also pass the usual similarity rule against `avoid` (the dictionary
    and the Zoogliography); only those near-misses are added to `rejected`."""
    start, end = "\x02", "\x03"
    real = set(real_words)
    all_real = "\n".join(real_words)  # one long text, for a quick "is it part of a real word" check
    existing_norm = list({_norm_term(t) for t in avoid if _norm_term(t)})
    originals = _originals(avoid)
    table = {}
    for w in real_words:
        padded = start * order + w + end
        for i in range(order, len(padded)):
            table.setdefault(padded[i - order:i], Counter())[padded[i]] += 1

    def near_real_word(w):
        if w in all_real:
            return True
        if any(w[i:j] in real for i in range(len(w)) for j in range(i + 5, len(w) + 1)):
            return True
        letters = "abcdefghijklmnopqrstuvwxyz"
        for i in range(len(w) + 1):
            if any(w[:i] + c + w[i:] in real for c in letters):  # one letter added
                return True
            if i < len(w) and (w[:i] + w[i + 1:] in real  # one letter removed
                               or any(w[:i] + c + w[i + 1:] in real for c in letters)):  # one letter changed
                return True
        return False

    rng = random.Random(seed_text)
    tried = set()
    for _ in range(5000):
        word = ""
        while len(word) < 24:
            options = table[(start * order + word)[-order:]]
            ch = rng.choices(list(options), weights=list(options.values()))[0]
            if ch == end:
                break
            word += ch
        if not 4 <= len(word) < 24 or word in tried:
            continue
        tried.add(word)
        if near_real_word(word):
            continue
        if not too_similar(word, existing_norm):
            return word
        if rejected is not None and _norm_term(word) not in existing_norm:
            rejected[word] = closest_match(word, originals)
    return ""


def english_sources(word, real_words, order=4, per_piece=8):
    """The real words that supplied the letters of `word`, for the card's hover
    panel. The page splits the word into pieces the same way, so it only needs
    a few (the shortest) real words for each piece, not the whole list."""
    start, end = "\x02", "\x03"
    padded_word = start * order + word
    padded_real = [start * order + w + end for w in real_words]
    pieces = []
    current = None
    for p in range(len(word)):
        pos = p + order
        hits = set()  # (which real word, where this letter sits in it)
        for o in range(order, 0, -1):
            run = padded_word[pos - o:pos + 1]
            for k, text in enumerate(padded_real):
                i = text.find(run)
                while i != -1:
                    hits.add((k, i + o))
                    i = text.find(run, i + 1)
            if hits:
                break
        if not hits:
            current = None
            continue
        if current is not None:
            carried_on = {(k, e) for k, e in hits if (k, e - 1) in current}
            if carried_on:
                current = pieces[-1] = carried_on
                continue
        current = hits
        pieces.append(hits)
    out = set()
    for hits in pieces:
        words = {real_words[k] for k, _ in hits}
        out.update(sorted(words, key=lambda w: (len(w), w))[:per_piece])
    return sorted(out)


def update_zoogliography(word, nonsense_word="", rejected=None, known_norm=(), seed_key="", latest_rejected=(), match_for=None, english_word=""):
    """Add the new words to the autozoog lists at the bottom of Zoogliography.txt
    (each kept A to Z): the normal guess to Unicyclist, the nonsense guess to
    Custom Unicyclist, and the English guess to English. Custom English and
    Metazoogs only get words from the bot, and are kept as they are.
    Everything above the first marker is left untouched."""
    if not ZOOG_TOKEN or not (word or nonsense_word or english_word):
        print("Skipping Zoogliography update (no token or no word).")
        return
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {ZOOG_TOKEN}",
    }
    url = f"{API_ROOT}/contents/{requests.utils.quote(ZOOG_FILE)}"

    def merged(old_lines, new_word):
        # Keep every earlier prediction, add the new one, and sort A to Z.
        words = {w.strip() for w in old_lines.splitlines() if w.strip()}
        if new_word and new_word.lower() not in {w.lower() for w in words}:
            words.add(new_word)
        return "\n".join(sorted(words, key=str.lower))

    for _ in range(3):
        resp = requests.get(url, headers=headers, params={"ref": GITHUB_BRANCH}, timeout=30)
        resp.raise_for_status()
        info = resp.json()
        text = base64.b64decode(info["content"]).decode("utf-8")
        body = ZOOG_SEED_RE.sub("", text).rstrip("\n")
        sections = zoog_sections(body)
        new_text = sections[""].rstrip("\n")
        for marker, new_word in ((ZOOG_UNICYCLIST_MARKER, word), (ZOOG_CUSTOM_UNICYCLIST_MARKER, nonsense_word),
                                 (ZOOG_ENGLISH_MARKER, english_word), (ZOOG_CUSTOM_ENGLISH_MARKER, ""),
                                 (ZOOG_METAZOOG_MARKER, "")):
            new_text += f"\n\n{marker}\n{merged(sections[marker], new_word)}"
        # Rejected guesses: every earlier one plus new ones, A to Z, one per line as "word | match".
        rejected_all = parse_rejected(sections[ZOOG_REJECTED_MARKER])
        have = {r.lower(): r for r in rejected_all}
        for w, m in (rejected or {}).items():
            if w.lower() not in have:
                rejected_all[w] = m
        # Drop any that are identical to an existing word or zoog (old ones too).
        rejected_all = {w: m for w, m in rejected_all.items() if _norm_term(w) not in known_norm}
        # Older ones saved without a match get one worked out now.
        if match_for:
            rejected_all = {w: m or match_for(w) for w, m in rejected_all.items()}
        if rejected_all:
            lines = [f"{w} | {m}" if m else w for w, m in sorted(rejected_all.items(), key=lambda x: x[0].lower())]
            new_text += f"\n\n{ZOOG_REJECTED_MARKER}\n" + "\n".join(lines)
        new_text += "\n\n--- Seed: " + json.dumps([seed_key, word, nonsense_word, list(latest_rejected), english_word], ensure_ascii=False) + " ---"
        if new_text == text.rstrip("\n"):
            return  # already up to date
        put = requests.put(
            url,
            headers=headers,
            json={
                "message": f"Update predicted next word: {word}; nonsense: {nonsense_word}; english: {english_word} [skip ci]",
                "content": base64.b64encode(new_text.encode("utf-8")).decode("ascii"),
                "sha": info["sha"],  # fails if the bot saved the file first
                "branch": GITHUB_BRANCH,
            },
            timeout=30,
        )
        if put.status_code in (200, 201):
            print(f"Zoogliography predicted words set to: {word} / nonsense: {nonsense_word} / english: {english_word}")
            return
        if put.status_code in (409, 422):
            continue  # the file changed while we worked; read it again and retry
        put.raise_for_status()


def api_get(url, params=None):
    resp = requests.get(url, headers=HEADERS, params=params, timeout=30)
    resp.raise_for_status()
    return resp


def get_all_commits():
    """Paginate through every commit on the branch."""
    commits = []
    page = 1
    while True:
        resp = api_get(
            f"{API_ROOT}/commits",
            params={"sha": GITHUB_BRANCH, "per_page": 100, "page": page},
        )
        batch = resp.json()
        if not batch:
            break
        commits.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return commits


def fetch_dictionary_file(filename):
    """Read the dictionary file through the API instead of raw.githubusercontent.com,
    whose cache can serve a version that is several minutes old."""
    resp = requests.get(
        f"{API_ROOT}/contents/{requests.utils.quote(filename)}",
        headers={**HEADERS, "Accept": "application/vnd.github.raw+json"},
        params={"ref": GITHUB_BRANCH},
        timeout=30,
    )
    resp.raise_for_status()
    resp.encoding = "utf-8"
    return resp.text


def sort_key_ignore_punct(s):
    term = s.split(" (")[0] if " (" in s else s
    term = re.sub(r"^[\W_]+", "", term)   # drop any leading symbols (', ", -, *, ...) so they sort by their first letter
    if term.lower().startswith("the "):
        term = re.sub(r"^[\W_]+", "", term[4:]) + ", the"   # strip again so "the 'thsma" sorts under T, not #
    # Punctuation anywhere in the word is ignored (p'pmpic sorts as ppmpic); spaces still count.
    return re.sub(r"[^\w ]|_", "", term).lower()


def fetch_raw(filename):
    url = f"{RAW_ROOT}/{requests.utils.quote(filename)}"
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    return resp.text


def _clean_term(raw_term):
    term = re.sub(r"\(pronounced:\s*[^)]+\)", "", raw_term, flags=re.IGNORECASE)
    term = re.sub(r"\[[^\]]+\]", "", term)
    return term.strip()


def _parse_entry_line(line):
    """Try progressively looser patterns to pull (term, pos, definition)
    out of one line, so entries with nonstandard punctuation aren't
    silently dropped from the definitions list."""
    # Normalize "(pos)-definition" (missing space before the dash) so
    # every pattern below can assume a space is there.
    line = re.sub(r"\)-", ") -", line)

    # 1. Strict standard pattern: "term (pos) - definition"
    m = re.match(ENTRY_PATTERN, line)
    if m:
        raw_term, pos, definition = m.groups()
        return _clean_term(raw_term), pos.strip(), definition.strip()

    # 2. Flexible: use the LAST "(...)" before " - " as the part-of-speech,
    #    everything before it is the term (handles terms that themselves
    #    contain parentheses, e.g. pronunciation guides).
    if "(" in line and ")" in line and " - " in line:
        left, _, definition = line.partition(" - ")
        paren_matches = list(re.finditer(r"\(([^)]+)\)", left))
        if paren_matches:
            term_part = left[: paren_matches[-1].start()].strip()
            if term_part and definition.strip():
                return _clean_term(term_part), paren_matches[-1].group(1).strip(), definition.strip()

    # 3. Em dash instead of " - "
    for sep in (" — ", " – "):
        if sep in line and "(" in line and ")" in line:
            left, _, definition = line.partition(sep)
            paren_matches = list(re.finditer(r"\(([^)]+)\)", left))
            if paren_matches and definition.strip():
                term_part = left[: paren_matches[-1].start()].strip()
                if term_part:
                    return _clean_term(term_part), paren_matches[-1].group(1).strip(), definition.strip()

    # 4. No parentheses at all, just "term - definition" (em/en dash or
    #    plain hyphen with spaces on both sides -- NOT a bare colon, which
    #    is too easy to false-positive on ordinary sentences). No pos tag
    #    available in this format.
    for sep in (" - ", " — ", " – "):
        if sep in line:
            term_part, _, definition = line.partition(sep)
            if term_part.strip() and definition.strip():
                return _clean_term(term_part), "", definition.strip()

    # 5. "term (pos): definition" -- colon right after the pos tag instead
    #    of " - ".
    m4 = re.match(r"^(.+?)\s*\(([^)]+)\)\s*:\s*(.+)$", line)
    if m4:
        term_part, pos, definition = m4.groups()
        if definition.strip():
            return _clean_term(term_part), pos.strip(), definition.strip()

    # 6. "term (pos) definition" -- no separator at all, just whitespace
    #    right after the pos tag. Skip if the "definition" captured is
    #    actually just a pronunciation guide (e.g. "/aenline/") with
    #    nothing else -- that's not real definition text.
    m5 = re.match(r"^(.+?)\s*\(([^)]+)\)\.?\s+(\S.*)$", line)
    if m5:
        term_part, pos, definition = m5.groups()
        if definition.strip() and not re.match(r"^/[^/]+/$", definition.strip()):
            return _clean_term(term_part), pos.strip(), definition.strip()

    return None


METADATA_LABELS = {
    "etymology", "derived terms", "synonym", "synonyms", "see also",
    "ex", "example", "notes", "antonym", "antonyms", "pronunciation",
}

POS_WORDS = ("noun", "verb", "adjective", "adverb", "interjection", "pronoun", "preposition")


def _is_metadata_line(line):
    """Lines that are part of an entry's metadata (etymology, examples,
    pronunciation, synonyms, numbered extra senses, a lone part-of-speech
    tag, ...) rather than the entry's own term/definition line."""
    stripped = line.strip()
    label = stripped.rstrip(":").lower()
    if label in METADATA_LABELS:
        return True
    if stripped.lower().startswith(
        ("etymology:", "derived terms:", "synonym:", "synonyms:", "see also:",
         "ex:", "example:", "notes:", "antonym:", "antonyms:", "- example:",
         "pronunciation:")
    ):
        return True
    if re.match(r"^\d+\.\s", stripped):
        return True
    if re.match(r"^\([^)]{1,12}\)\.?$", stripped):
        return True
    if re.match(r"^[a-zA-Z\-']+\)$", stripped):
        return True
    return False


def _make_entry(term, pos, definition):
    return {"term": term, "etymology": "", "pronunciation": "", "related": {},
            "sections": [{"pos": pos, "defs": [{"text": definition, "examples": []}]}]}


def _emit(results, entry):
    term = entry["term"]
    results.append(dict(entry, primary=True))
    # " / " (spaces both sides) separates alternate spellings; a slash
    # without those spaces is part of the word.
    if re.search(r"\s/\s", term):
        for part in re.split(r"\s+/\s+", term):
            part = part.strip()
            if part and part != term:
                results.append(dict(entry, term=part, primary=False))
    if re.match(r"^the\s+", term, re.IGNORECASE):
        results.append(dict(entry, term=re.sub(r"^the\s+", "", term, flags=re.IGNORECASE), primary=False))


def _parse_block_structured(block_lines):
    """Read one hyphen block: several parts of speech, numbered senses,
    examples, Etymology and Pronunciation. Old-style blocks (definition on
    later lines, quote lines, Etymology above the definition) still work."""
    term = None
    sections, cur, sense = [], None, None
    last = None
    ety = []
    pron = ""
    related = {}   # "Synonyms" / "Antonyms" / "Derived Terms" / "See Also" -> the words listed after it

    for line in block_lines:
        if not line:
            continue
        m = re.match(r"^etymology:\s*(.*)$", line, re.IGNORECASE)
        if m:
            ety.append(m.group(1).strip()); last = "ety"; continue
        m = re.match(r"^pronunciation:\s*(.*)$", line, re.IGNORECASE)
        if m:
            pron = m.group(1).strip(); last = "pron"; continue
        m = re.match(r"^(?:-\s*)?(?:examples?|ex):\s*(.*)$", line, re.IGNORECASE)
        if m:
            if sense is not None:
                sense["examples"].append(m.group(1).strip())
                last = "ex"
            else:
                last = "other"
            continue
        m = re.match(r"^(?:-\s*)?(derived terms?|synonyms?|antonyms?|see also)\s*:\s*(.*)$", line, re.IGNORECASE)
        if m:
            label = {"de": "Derived Terms", "sy": "Synonyms", "an": "Antonyms", "se": "See Also"}[m.group(1)[:2].lower()]
            words = m.group(2).strip()
            if words:
                related[label] = f"{related[label]}, {words}" if label in related else words
            last = "other"; continue
        if re.match(r"^(?:-\s*)?notes\s*:", line, re.IGNORECASE):
            last = "other"; continue
        m = re.match(r"^(\d+)\.\s+(.*)$", line)
        if cur is not None and m:
            sense = {"text": m.group(2).strip(), "examples": []}
            cur["defs"].append(sense); last = "def"; continue

        parsed = _parse_entry_line(line)
        if parsed and (term is None or parsed[0].lower() == term.lower()):
            if term is None:
                term = parsed[0]
            cur = {"pos": parsed[1], "defs": []}
            sense = {"text": re.sub(r"^1\.\s+", "", parsed[2]), "examples": []}
            cur["defs"].append(sense); sections.append(cur); last = "def"; continue

        if re.match(r"^\([^)]{1,12}\)\.?$", line) or line.lower() in POS_WORDS:
            continue  # lone part-of-speech subheading

        text = re.sub(r"^-\s*", "", line)
        if term is None:
            # "term (pos)" with the definition on the next lines, or a bare term line
            bare = re.sub(r"\s*/[^/]+/\s*$", "", line)
            pm = re.search(r"\(([^)]{1,20})\)\.?\s*$", bare)
            pos = pm.group(1).strip() if pm else ""
            term = _clean_term(re.sub(r"\s*\([^)]{1,20}\)\.?\s*$", "", bare).strip())
            if not term:
                term = None
                continue
            cur = {"pos": pos, "defs": []}; sections.append(cur)
            sense = None; last = "need"
        elif last == "need":
            sense = {"text": text, "examples": []}
            cur["defs"].append(sense); last = "def"
        elif last == "ety" and ety:
            ety[-1] += " " + text
        elif last == "ex" and sense is not None:
            sense["examples"].append(text)
        elif last == "def" and sense is not None:
            if re.match(r"^[\"“'‘]", text) and not sense["examples"]:
                sense["examples"].append(text)
                last = "ex"
            else:
                sense["text"] += "; " + text

    sections = [s for s in sections if any(d["text"] for d in s["defs"])]
    if not term or not sections:
        return None
    return {"term": term, "sections": sections,
            "etymology": " ".join(e for e in ety if e).strip(), "pronunciation": pron, "related": related}


def _process_block(results, block_lines):
    entry = _parse_block_structured(block_lines)
    if entry:
        _emit(results, entry)


def extract_definitions(content):
    """Return a list of entry dicts: term, sections (pos + numbered senses +
    examples), etymology, pronunciation, primary. A word with several parts
    of speech is ONE entry with several sections. primary is True for the
    real term and False for a derived alternate form (a " / "-split variant
    or a "the "-stripped variant).

    Uses a simple linear state machine (in-block / not-in-block) so a stray
    "-----" line cannot swallow the entries after it."""
    if "-----DICTIONARY PROPER-----" not in content:
        return []
    body = content.split("-----DICTIONARY PROPER-----", 1)[1]

    results = []
    in_block = False
    block_lines = []

    for raw_line in body.split("\n"):
        line = raw_line.strip()

        if re.match(r"^-{20,}$", line):
            if in_block:
                _process_block(results, block_lines)
                block_lines = []
                in_block = False
            else:
                in_block = True
                block_lines = []
            continue

        if in_block:
            block_lines.append(line)
        else:
            if not line or _is_metadata_line(line):
                continue
            parsed = _parse_entry_line(line)
            if parsed:
                _emit(results, _make_entry(parsed[0], parsed[1], parsed[2]))

    if in_block and block_lines:
        _process_block(results, block_lines)

    return results


# Standard part-of-speech abbreviation variants (as used across Merriam-
# Webster, Oxford, and Wiktionary conventions), mapped to one canonical
# label so "n." / "n" / "noun" all count as the same pie slice. Includes
# a few tags this dictionary uses that aren't in standard style guides
# (expr., ono., acr.) grouped under their closest real category.
POS_NORMALIZATION = {
    # Noun
    "n": "Noun", "noun": "Noun", "nn": "Noun", "s": "Noun", "sb": "Noun",
    # Proper noun
    "pn": "Proper Noun", "propern": "Proper Noun", "propernoun": "Proper Noun", "propn": "Proper Noun",
    # Mass / uncountable noun (kept distinct -- meaningfully different from a plain noun)
    "massn": "Mass Noun", "massnoun": "Mass Noun", "uncountable": "Mass Noun", "uncountablen": "Mass Noun",
    # Verb (transitive/intransitive folded into plain Verb)
    "v": "Verb", "verb": "Verb", "vb": "Verb",
    "vt": "Verb", "vtr": "Verb", "vi": "Verb", "vintr": "Verb",
    "phrasalv": "Verb", "phrasalverb": "Verb",
    # Adjective
    "adj": "Adjective", "adjective": "Adjective", "a": "Adjective",
    # Adverb
    "adv": "Adverb", "adverb": "Adverb",
    # Pronoun
    "pron": "Pronoun", "pronoun": "Pronoun",
    # Preposition
    "prep": "Preposition", "preposition": "Preposition",
    # Conjunction
    "conj": "Conjunction", "conjunction": "Conjunction",
    # Determiner / article
    "det": "Determiner", "determiner": "Determiner", "art": "Determiner", "article": "Determiner",
    # Interjection
    "int": "Interjection", "inter": "Interjection", "interj": "Interjection",
    "interjection": "Interjection", "excl": "Interjection", "exclamation": "Interjection",
    # Expression / idiom / phrase
    "expr": "Expression", "expression": "Expression",
    "idiom": "Expression", "phr": "Expression", "phrase": "Expression", "saying": "Expression",
    # Abbreviation
    "abbr": "Abbreviation", "abbreviation": "Abbreviation", "abbrev": "Abbreviation",
    # Acronym / initialism
    "acr": "Acronym", "acro": "Acronym", "acronym": "Acronym",
    "init": "Acronym", "initialism": "Acronym",
    # Onomatopoeia
    "ono": "Onomatopoeia", "onom": "Onomatopoeia", "onomatopoeia": "Onomatopoeia", "onomatopoeic": "Onomatopoeia",
    # Particle
    "part": "Particle", "particle": "Particle",
    # Suffix / prefix / infix / combining form
    "suffix": "Suffix", "suf": "Suffix", "suff": "Suffix",
    "prefix": "Prefix", "pref": "Prefix",
    "infix": "Infix",
    "combform": "Combining Form", "combiningform": "Combining Form",
    # Alternate/variant form marker
    "alt": "Alternate Form", "alternate": "Alternate Form", "alternateform": "Alternate Form",
    "var": "Alternate Form", "variant": "Alternate Form", "altform": "Alternate Form",
    # Numeral
    "num": "Numeral", "numeral": "Numeral", "number": "Numeral",
    # Auxiliary / modal verb
    "aux": "Auxiliary Verb", "auxiliary": "Auxiliary Verb", "auxiliaryverb": "Auxiliary Verb",
    "modal": "Auxiliary Verb", "modalv": "Auxiliary Verb", "modalverb": "Auxiliary Verb",
    # Contraction / clipping
    "contr": "Contraction", "contraction": "Contraction",
    "clipping": "Clipping", "clip": "Clipping",
    # Symbol / letter
    "sym": "Symbol", "symbol": "Symbol", "letter": "Letter",
    # Gerund / participle
    "ger": "Gerund", "gerund": "Gerund",
    "ptcp": "Participle", "participle": "Participle",
    # Proverb / collocation
    "prov": "Proverb", "proverb": "Proverb",
    "colloc": "Collocation", "collocation": "Collocation",
    # Usage/register labels this dictionary sometimes uses in place of a
    # real POS tag
    "slang": "Slang", "colloq": "Colloquial", "colloquial": "Colloquial",
    "informal": "Informal", "vulgar": "Vulgar", "derog": "Derogatory", "derogatory": "Derogatory",
    "archaic": "Archaic", "obs": "Obsolete", "obsolete": "Obsolete",
    "dial": "Dialectal", "dialect": "Dialectal", "dialectal": "Dialectal",
    # Interrogative / demonstrative / quantifier / classifier
    "interrog": "Interrogative", "interrogative": "Interrogative",
    "dem": "Demonstrative", "demonstrative": "Demonstrative",
    "quant": "Quantifier", "quantifier": "Quantifier",
    "class": "Classifier", "classifier": "Classifier",
    # Honorific / salutation
    "honorific": "Honorific", "salutation": "Salutation",
}


def _normalize_pos(raw_pos):
    """Map a huge range of amateur-written pos tags to one canonical label.
    Rather than enumerate every punctuation/spacing variant, this strips
    ALL periods/commas/spaces before lookup (so "v.t.", "vt", "v t", and
    "v.t" all collapse to the same key), then falls back to a naive
    singular/plural fold ("nouns" / "verbs" / "adjs" -> "noun" / "verb" /
    "adj") before giving up and just showing the tag as its own slice."""
    if not raw_pos or not raw_pos.strip():
        return "(no pos)"
    raw = raw_pos.strip()
    key = re.sub(r"[.,\s]", "", raw.lower())
    if key in POS_NORMALIZATION:
        return POS_NORMALIZATION[key]
    if key.endswith("s") and key[:-1] in POS_NORMALIZATION:
        return POS_NORMALIZATION[key[:-1]]
    if key.endswith("es") and key[:-2] in POS_NORMALIZATION:
        return POS_NORMALIZATION[key[:-2]]
    return raw

def _split_pos(raw_pos):
    """Split one raw pos label into (real parts of speech, extra tags).
    "Cyrilism, v."  -> (["Verb"], ["Cyrilism"])   any "...ism" word is a tag
    "mass n."       -> (["Noun"], ["Uncountable"])
    "v. + pron."    -> (["Verb", "Pronoun"], [])"""
    labels, tags = [], []
    for tok in re.split(r"\s*(?:,|\+|/|&|;)\s*", raw_pos or ""):
        tok = tok.strip()
        if not tok:
            continue
        if re.fullmatch(r"[A-Za-z]+ism", tok, re.IGNORECASE):
            tag = tok[0].upper() + tok[1:]
            if tag not in tags:
                tags.append(tag)
            continue
        label = _normalize_pos(tok)
        if label == "Mass Noun":
            label = "Noun"
            if "Uncountable" not in tags:
                tags.append("Uncountable")
        if label not in labels:
            labels.append(label)
    return labels, tags


def fetch_scrabble_words():
    """Load the Scrabble word list into a set of uppercase words."""
    text = fetch_raw(SCRABBLE_FILE)
    return {line.strip().upper() for line in text.splitlines() if line.strip()}


def strip_accents(s):
    """Fold accented characters to their plain ASCII equivalent, e.g.
    café -> cafe, naïve -> naive."""
    return "".join(
        c for c in unicodedata.normalize("NFKD", s)
        if not unicodedata.combining(c)
    )


def scrabble_status(term, scrabble_set):
    """Returns 'legal', 'phrase', 'normalized', 'both', or 'illegal'.

    'legal'      -- the term, letters-only, is a single unbroken word in
                     the list exactly as typed.
    'phrase'     -- legal as SEPARATE words: two or more words (split on
                     spaces, hyphens, slashes) and every one is in the list.
    'normalized' -- legal JOINED into one word: only legal after removing
                     spaces, hyphens, apostrophes, and accents.
    'both'       -- passes both the separate-words and the joined test.
    'illegal'    -- not in the list either way.
    """
    stripped_raw = term.strip()
    if re.fullmatch(r"[A-Za-z]+", stripped_raw) and stripped_raw.upper() in scrabble_set:
        return "legal"

    pieces = re.split(r"[\s\-\u2013\u2014/]+", strip_accents(stripped_raw))
    words = [re.sub(r"[^A-Za-z]", "", p) for p in pieces if p]
    is_phrase = len(words) >= 2 and all(w and w.upper() in scrabble_set for w in words)

    joined = re.sub(r"[^A-Za-z]", "", strip_accents(stripped_raw))
    is_joined = bool(joined) and joined.upper() in scrabble_set

    if is_phrase and is_joined:
        return "both"
    if is_phrase:
        return "phrase"
    if is_joined:
        return "normalized"
    return "illegal"


def build_dictionary_pdf(rows, out_path, version_label):
    """Writes the whole dictionary as a printed-book style PDF: a cover page, a "How to Use This
    Dictionary" page (explains the entry formatting with a real entry as the example), then two columns
    of small serif type with a book-style guide word (left pages: first word, right pages: last word), a page number
    and gutter margins (wider toward the spine), then a back cover. Page 1 = the how-to page (a right-hand page).
    The PDF viewer's sidebar gets an A-Z list of bookmarks (not printed on the pages)."""
    from xml.sax.saxutils import escape
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.units import inch
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib import colors
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Paragraph, NextPageTemplate, PageBreak, Spacer

    # A serif font with plain, bold and italic looks, like a printed dictionary. The first one found
    # is used; the built-in Times is the backup (it cannot show some special letters).
    font, bold, italic = "Times-Roman", "Times-Bold", "Times-Italic"
    candidates = [
        ("/usr/share/fonts/truetype/liberation/LiberationSerif-", ["Regular", "Bold", "Italic", "BoldItalic"]),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSerif", ["", "-Bold", "-Italic", "-BoldItalic"]),
    ]
    for prefix, suffixes in candidates:
        try:
            for name, suffix in zip(["DictR", "DictB", "DictI", "DictBI"], suffixes):
                pdfmetrics.registerFont(TTFont(name, f"{prefix}{suffix}.ttf"))
            pdfmetrics.registerFontFamily("DictR", normal="DictR", bold="DictB", italic="DictI", boldItalic="DictBI")
            font, bold, italic = "DictR", "DictB", "DictI"
            break
        except Exception:
            continue

    body = ParagraphStyle("body", fontName=font, fontSize=10.5, leading=12,
                          leftIndent=6, firstLineIndent=-6, spaceAfter=0.8)
    letter_style = ParagraphStyle("letter", fontName=bold, fontSize=15, leading=18, alignment=TA_CENTER,
                                  spaceBefore=8, spaceAfter=3, keepWithNext=1)

    def bold_headword(example, term):
        """Makes the entry's own word bold inside its example sentence, including simple word endings
        (deed for de, unicitously for unicitous, biebing for biebe). Each spelling in "a / b" is tried."""
        for spelling in re.split(r"\s+/\s+", term):
            spelling = re.sub(r"^[\W_]+", "", spelling).strip()
            if not spelling:
                continue
            whole = re.escape(escape(spelling)) + r"(?:s|es|d|ed|ing|er|ers|ly|ally|ity|ness|'s|\u2019s)?"
            forms = [whole]
            if spelling.lower().endswith("e") and len(spelling) > 2:
                forms.append(re.escape(escape(spelling[:-1])) + r"(?:ing|ed|er|ers)")   # biebe -> biebing
            pattern = re.compile(r"(?<![\w])(" + "|".join(forms) + r")(?![\w])", re.IGNORECASE)
            hits = 0
            pieces = re.split(r"(<[^>]+>)", example)          # only change plain text, never inside a link tag
            for i, piece in enumerate(pieces):
                if not piece.startswith("<"):
                    pieces[i], n = pattern.subn(r"<b>\1</b>", piece)
                    hits += n
            if hits:
                return "".join(pieces)
        return example

    def entry_markup(r):
        """Lays out one entry the way Merriam-Webster does:
        headword, pronunciation between backslashes, part of speech, [etymology], 1 meaning <example> 2 meaning ..."""
        text = f'<a name="{anchor[r["term"]]}"/><b>{escape(r["term"])}</b>'
        pron = (r.get("pronunciation") or "").strip().strip("/").strip()
        if pron:
            text += f" \\{escape(pron)}\\"          # Webster puts pronunciations between backslashes
        ety = (r.get("etymology") or "").strip()
        ety_markup = f" [{linkify(ety, r['term'])}]" if ety else ""
        parts = []
        for sec in r["sections"]:
            defs = [d for d in sec["defs"] if d["text"]]
            if not defs:
                continue
            pos = f"<i>{escape(sec['pos'])}</i>" if sec["pos"] else ""
            if not parts and ety_markup:          # the etymology comes once, after the first part of speech
                pos += ety_markup
                ety_markup = ""

            def sense(d):
                out = linkify(d["text"], r["term"])
                for ex in d.get("examples") or []:
                    ex = ex.strip().strip('"\u201c\u201d').strip()
                    if ex:
                        out += f" &lt;<i>{bold_headword(linkify(ex, r['term']), r['term'])}</i>&gt;"   # examples in angle brackets, in italics
                return out

            if len(defs) == 1:
                meaning = sense(defs[0])
            else:
                meaning = " ".join(f"<b>{i}</b> {sense(d)}" for i, d in enumerate(defs, 1))
            parts.append((pos + " " if pos else "") + meaning)
        if ety_markup:                            # no part of speech at all, so it goes after the headword
            text += ety_markup
        if parts:
            text += " " + " &mdash; ".join(parts)
        for label in ("Synonyms", "Antonyms", "Derived Terms", "See Also"):     # shown last, with the label in bold
            words = (r.get("related") or {}).get(label)
            if words:
                text += f" <b>{label}:</b> {linkify(words, r['term'])}"
        return text

    entries = sorted((r for r in rows if r["primary"]), key=lambda r: sort_key_ignore_punct(r["term"]))

    # ---- clickable cross-references (same matching as linkify() in wiktionary.html) ----
    # Every entry gets an invisible bookmark; a mention of another entry in a definition, example or
    # etymology becomes a link that jumps to that bookmark. The text looks exactly the same.
    anchor = {r["term"]: f"e{i}" for i, r in enumerate(entries)}

    def inflections(w):   # simple plural and verb endings, like wiktionary.html
        out = [w + "s", w + "es", w + "ed", w + "d", w + "ing"]
        if re.search(r"[^aeiou]y$", w):
            out += [w[:-1] + "ies", w[:-1] + "ied"]
        if w.endswith("e"):
            out.append(w[:-1] + "ing")
        if re.search(r"[^aeiou][aeiou][bdgklmnprstz]$", w):
            out += [w + w[-1] + "ed", w + w[-1] + "ing"]
        return out

    link_map = {}
    for e in entries:
        link_map.setdefault(e["term"].lower(), e["term"])
    for e in entries:   # each spelling in "a / b" links to its entry too
        for sp in re.split(r"\s+/\s+", e["term"]):
            if sp.strip():
                link_map.setdefault(sp.strip().lower(), e["term"])
    for key, term in list(link_map.items()):   # real entries always win over a word ending
        m = re.match(r"^(.*?)([^\W\d_]{3,})$", key)
        if m:
            for v in inflections(m.group(2)):
                link_map.setdefault(m.group(1) + v, term)
    link_terms = sorted((k for k in link_map if k.strip()), key=len, reverse=True)
    link_re = re.compile(r"(?<![\w])(?:" + "|".join(map(re.escape, link_terms)) + r")(?![\w])", re.IGNORECASE)

    def linkify(text, self_term):
        """Escapes text for the PDF and turns mentions of other entries into links (never the entry itself)."""
        out, last = "", 0
        for m in link_re.finditer(text):
            target = link_map.get(m.group(0).lower())
            out += escape(text[last:m.start()])
            if target and target != self_term and target in anchor:
                out += f'<a href="#{anchor[target]}">{escape(m.group(0))}</a>'
            else:
                out += escape(m.group(0))
            last = m.end()
        return out + escape(text[last:])

    # Page size of a real Merriam-Webster's Collegiate Dictionary (about 7 x 9.5 inches), two columns like it.
    page_w, page_h = 7 * inch, 9.5 * inch
    side, gap, bottom, top = 36, 16, 36, 48
    col_w = (page_w - 2 * side - gap) / 2
    # Gutter margins for binding: the inner edge (toward the spine) is wider than the outer edge.
    # Page numbers count from the first page inside the cover (the inside of the front cover is blank
    # when printed), so page 1 is the how-to page, a right-hand page: odd pages are right-hand pages.
    inner, outer = 44, 2 * side - 44      # same total as before, so the columns keep their width
    FRONT_PAGES = 1                       # only the cover comes before page 1

    def left_margin(page_number):
        """Right-hand (odd) pages have the spine on their left, left-hand (even) pages on their right."""
        return inner if page_number % 2 else outer
    # The cover was designed on a letter-size page, so it is drawn at letter size and shrunk to fit.
    cover_w, cover_h = letter

    # ---- cover: burgundy with gold lettering and a double gold border ----
    gold = colors.HexColor("#d9b95b")
    cover_bg = colors.HexColor("#5e0f1d")
    month_year = datetime.now(CENTRAL).strftime("%B %Y")

    def spaced(canvas, y, text, face, size, space):
        w = stringWidth(text, face, size) + space * (len(text) - 1)
        t = canvas.beginText(cover_w / 2 - w / 2, y)
        t.setFont(face, size)
        t.setCharSpace(space)
        t.textOut(text)
        t.setCharSpace(0)   # otherwise the spacing leaks into the text drawn after it
        canvas.drawText(t)

    def rule(canvas, y):
        cx = cover_w / 2
        canvas.setLineWidth(1)
        canvas.line(120, y, cx - 12, y)
        canvas.line(cx + 12, y, cover_w - 120, y)
        p = canvas.beginPath()
        p.moveTo(cx - 8, y)
        p.lineTo(cx, y + 6)
        p.lineTo(cx + 8, y)
        p.lineTo(cx, y - 6)
        p.close()
        canvas.drawPath(p, fill=1, stroke=0)

    def draw_cover(canvas, doc):
        canvas.saveState()
        canvas.scale(page_w / cover_w, page_h / cover_h)
        canvas.setFillColor(cover_bg)
        canvas.rect(0, 0, cover_w, cover_h, stroke=0, fill=1)
        canvas.setStrokeColor(gold)
        canvas.setFillColor(gold)
        canvas.setLineWidth(3)
        canvas.rect(28, 28, cover_w - 56, cover_h - 56, stroke=1, fill=0)
        canvas.setLineWidth(1)
        canvas.rect(38, 38, cover_w - 76, cover_h - 76, stroke=1, fill=0)
        spaced(canvas, 660, "GILBERT'S", bold, 54, 4)
        rule(canvas, 622)
        spaced(canvas, 575, "UNABRIDGED", bold, 24, 8)
        spaced(canvas, 520, "DICTIONARY", bold, 44, 5)
        rule(canvas, 485)
        canvas.setLineWidth(2)
        canvas.circle(cover_w / 2, 340, 72, stroke=1, fill=0)
        canvas.setLineWidth(0.8)
        canvas.circle(cover_w / 2, 340, 66, stroke=1, fill=0)
        canvas.setFont(bold, 78)
        canvas.drawCentredString(cover_w / 2, 313, "G")
        canvas.setFont(italic, 14)
        canvas.drawCentredString(cover_w / 2, 215, f"Containing {len(entries):,} entries")
        canvas.setFont(font, 11)
        canvas.drawCentredString(cover_w / 2, 192, f"Version {version_label}  -  {month_year}")
        spaced(canvas, 90, "THE UNICYCLIST DICTIONARY", font, 10, 3)
        canvas.restoreState()

    # ---- back cover: same burgundy and gold border, with only the founding date ----
    def draw_back_cover(canvas, doc):
        canvas.saveState()
        canvas.scale(page_w / cover_w, page_h / cover_h)
        canvas.setFillColor(cover_bg)
        canvas.rect(0, 0, cover_w, cover_h, stroke=0, fill=1)
        canvas.setStrokeColor(gold)
        canvas.setFillColor(gold)
        canvas.setLineWidth(3)
        canvas.rect(28, 28, cover_w - 56, cover_h - 56, stroke=1, fill=0)
        canvas.setLineWidth(1)
        canvas.rect(38, 38, cover_w - 76, cover_h - 76, stroke=1, fill=0)
        canvas.setFont(italic, 16)
        canvas.drawCentredString(cover_w / 2, cover_h / 2 - 6, "Established April 17, 2024")
        canvas.restoreState()

    # ---- inside pages: thin lines between columns, guide words and page number at the top ----
    def draw_rules(canvas, doc):
        canvas.saveState()
        canvas.setLineWidth(0.3)
        x = left_margin(doc.page - FRONT_PAGES) + col_w + gap / 2   # the line between the two columns
        canvas.line(x, bottom, x, page_h - top)
        canvas.restoreState()

    def draw_header(canvas, doc):
        terms = doc.page_terms.get(doc.page)
        y = page_h - top + 14
        canvas.saveState()
        canvas.setFont(bold, 8.5)
        # Book style, like a printed dictionary: left-hand (even) pages show their first word at the
        # top left, right-hand (odd) pages show their last word at the top right. Dictionary page 1
        # comes after the cover and how-to page, so it is a right-hand page.
        n = doc.page - FRONT_PAGES
        lm = left_margin(n)
        rm = page_w - (2 * side - lm)       # x of the right edge of the text area
        if terms:
            if n % 2 == 0:
                canvas.drawString(lm, y, terms[0])
            else:
                canvas.drawRightString(rm, y, terms[-1])
        canvas.setFont(font, 8.5)
        canvas.drawCentredString((lm + rm) / 2, y, str(n))
        canvas.setLineWidth(0.4)
        canvas.line(lm, y - 4, rm, y - 4)
        canvas.restoreState()

    class DictDoc(BaseDocTemplate):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.page_terms = {}   # page number -> the words on that page, in order

        def afterFlowable(self, flowable):
            letter_mark = getattr(flowable, "letter_mark", None)
            if letter_mark:   # A-Z bookmarks in the PDF viewer's sidebar (nothing is printed)
                key = "letter-" + letter_mark
                self.canv.bookmarkPage(key)
                self.canv.addOutlineEntry(getattr(flowable, "letter_label", letter_mark), key, level=0)
                self.canv.showOutline()   # open the sidebar when the PDF is opened
            term = getattr(flowable, "term", None)
            if term:
                self.page_terms.setdefault(self.page, []).append(term)

    # ---- "How to Use This Dictionary" page, between the cover and the dictionary ----

    def example_score(r):
        """Higher = shows off more of the formatting. Used to pick the sample entry on the how-to page."""
        senses = [d for sec in r["sections"] for d in sec["defs"] if d["text"]]
        return (bool((r.get("pronunciation") or "").strip()) + bool((r.get("etymology") or "").strip())
                + any(d.get("examples") for d in senses) + (len(senses) > 1))

    # Same entry every build (best score, then shortest, then alphabetical), short enough to read easily.
    candidates = [r for r in entries if len(entry_markup(r)) < 700] or entries
    sample = min(candidates, key=lambda r: (-example_score(r), len(entry_markup(r)), r["term"].lower()))
    sample_markup = re.sub(r'<a name="[^"]*"/>', "", entry_markup(sample))   # its bookmark stays on the real entry only

    howto_title = ParagraphStyle("howto_title", fontName=bold, fontSize=17, leading=21, alignment=TA_CENTER, spaceAfter=10)
    howto_text = ParagraphStyle("howto_text", fontName=font, fontSize=10.5, leading=14, spaceAfter=6)
    howto_sample = ParagraphStyle("howto_sample", parent=body, fontSize=11.5, leading=14.5,
                                  leftIndent=24, rightIndent=18, firstLineIndent=-6, spaceBefore=4, spaceAfter=12)
    howto_item = ParagraphStyle("howto_item", parent=howto_text, leftIndent=14, firstLineIndent=-10, spaceAfter=4)
    howto_items = [
        "<b>Bold word</b> at the start: the headword, the word being defined. Other spellings are separated by a slash (/).",
        "\\<b>Backslashes</b>\\: how the word is pronounced.",
        "<i>Italics</i> after the headword: the part of speech (<i>n.</i> noun, <i>v.</i> verb, <i>adj.</i> adjective, "
        "<i>adv.</i> adverb, <i>p.n.</i> proper noun, <i>inter.</i> interjection, and so on).",
        "[<b>Square brackets</b>]: where the word came from (its etymology).",
        "<b>1</b>, <b>2</b>, ...: numbers in bold separate the different meanings of a word.",
        "&lt;<i>Angle brackets</i>&gt;: an example sentence in italics, with the headword in bold.",
        "&mdash; <b>A long dash</b>: starts the next part of speech when a word can be used more than one way.",
        "<b>Guide words</b> at the top of each page: the first entry on a left-hand page, the last entry on a right-hand page.",
        "<b>Mentions of other entries</b> inside a definition can be clicked to jump to that entry. They look like normal text.",
    ]
    howto_story = [
        NextPageTemplate("howto"), PageBreak(),
        Paragraph("How to Use This Dictionary", howto_title),
        Paragraph("Each entry follows the same layout. For example:", howto_text),
        Paragraph(sample_markup, howto_sample),
        Paragraph("What each part means:", howto_text),
    ] + [Paragraph("&bull; " + t, howto_item) for t in howto_items] + [
        Paragraph("Not every entry has every part. Many have only a headword, a part of speech and a meaning.", howto_text),
    ]

    doc = DictDoc(out_path, pagesize=(page_w, page_h), title="Gilbert's Unabridged Dictionary", author="Gilbert")
    cover_frame = Frame(0, 0, 10, 10)
    def col_frames(left):
        return [Frame(left + i * (col_w + gap), bottom, col_w, page_h - top - bottom,
                      leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0) for i in range(2)]
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[cover_frame], onPage=draw_cover),
        # page 1 (right-hand page), so its wider margin is on the left
        PageTemplate(id="howto", frames=[Frame(left_margin(1) + 18, bottom, page_w - 2 * side - 36, page_h - top - bottom)]),
        # dictionary pages alternate left-hand (even) and right-hand (odd), starting on page 2 (left)
        # (switched with a NextPageTemplate cycle below; autoNextPageTemplate repeats a side every other page)
        PageTemplate(id="cols_left", frames=col_frames(left_margin(2)), onPage=draw_rules, onPageEnd=draw_header),
        PageTemplate(id="cols_right", frames=col_frames(left_margin(1)), onPage=draw_rules, onPageEnd=draw_header),
        PageTemplate(id="back", frames=[Frame(0, 0, page_w, page_h)], onPage=draw_back_cover),
    ])

    story = howto_story + [NextPageTemplate(["cols_left", "cols_right"]), PageBreak()]
    def first_letter(r):
        first = sort_key_ignore_punct(r["term"])[:1].upper()
        return first if first.isalpha() else "#"
    letter_counts = Counter(first_letter(r) for r in entries)   # shown in the sidebar, e.g. "S (212)"
    current = None
    for r in entries:
        first = first_letter(r)
        if first != current:
            current = first
            heading = Paragraph(escape(first), letter_style)
            heading.letter_mark = first
            heading.letter_label = f"{first} ({letter_counts[first]:,})"
            story.append(heading)
        para = Paragraph(entry_markup(r), body)
        para.term = r["term"]
        story.append(para)
    story += [NextPageTemplate("back"), PageBreak(), Spacer(1, 1)]   # the Spacer makes the back page exist
    doc.build(story)


def main():
    commits = get_all_commits()

    # --- Every "word added" commit, newest first ---
    # These are only candidates: a word can be added and then deleted later
    # (we changed our mind), and the commit message for the add stays in the
    # history forever. Below, once the current dictionary is loaded, adds
    # whose word no longer exists are thrown out so they cannot show up as
    # the most recent word or inflate the charts.
    # Greedy on purpose: the term is everything up to the LAST quote on the
    # line, so terms with apostrophes (like "ain't") are not cut short.
    add_re = re.compile(r"with new term '(.+)'")
    # written by the bot when a word is edited ("renamed"), or "rename" in older commits
    rename_re = re.compile(r"renamed? '(.+)' to '(.+)'")
    adds = []
    renames = []  # (timestamp, old term, new term)
    for c in commits:
        m = add_re.search(c["commit"]["message"])
        if m:
            ts = c["commit"]["author"]["date"]
            adds.append({"date": to_central_date(ts), "term": m.group(1), "timestamp": ts})
        rm = rename_re.search(c["commit"]["message"])
        if rm:
            renames.append((c["commit"]["author"]["date"], rm.group(1), rm.group(2)))

    # A word renamed by an edit keeps the date it was first added, under its new name.
    for a in adds:
        cur_ts = a["timestamp"]
        for _ in range(20):  # follow a chain of renames, oldest first
            nxt = min((r for r in renames if r[0] > cur_ts and r[1].lower() == a["term"].lower()), default=None)
            if not nxt:
                break
            a["term"], cur_ts = nxt[2], nxt[0]

    # --- Latest file: entries, letter breakdown, word/definition extremes ---
    latest_name = f"{FILE_PREFIX}{FILE_EXTENSION}"
    content = fetch_dictionary_file(latest_name)
    version_match = re.search(r"\s(v[\d.]+)\s", content.split("\n", 1)[0])
    latest_label = f"{FILE_PREFIX} {version_match.group(1)}{FILE_EXTENSION}" if version_match else latest_name

    # The CORPUS block is just a comma-joined index and can't reliably be
    # split back into terms -- a term that itself contains a comma (e.g.
    # the idiom "If it ain't fixed, don't break it") is indistinguishable
    # from two separate terms once it's been joined with ", ". So the
    # term list comes from the DICTIONARY PROPER parse instead, which is
    # delimited by "-----" lines and never splits inside a term.
    raw_rows = extract_definitions(content)
    all_terms = sorted(
        {r["term"] for r in raw_rows if r["primary"]},
        key=sort_key_ignore_punct,
    )
    total_entries = len(all_terms)

    # --- Keep only adds whose word is still in the dictionary ---
    current_terms = {r["term"].strip().lower() for r in raw_rows}

    def still_in_dictionary(term):
        t = term.strip().lower()
        if t in current_terms or _clean_term(t).lower() in current_terms:
            return True
        # entries written as "a / b" are stored as separate terms
        parts = [p.strip() for p in re.split(r"\s+/\s+", t) if p.strip()]
        return len(parts) > 1 and all(p in current_terms for p in parts)

    # An add's word may be written a little differently from the entry today ("intershoob/ interdoob",
    # double spaces, or just one spelling of what is now "cycsmith / unicyclinguist"). Map it to the
    # entry's current name so it keeps its date and isn't counted as a different word.
    def _norm(t):
        return re.sub(r"\s*/\s*", " / ", re.sub(r"\s+", " ", t.strip().lower()))
    name_of, part_of = {}, {}
    for r in raw_rows:
        if r["primary"]:
            name_of.setdefault(_norm(r["term"]), r["term"])
            for part in _norm(r["term"]).split(" / "):
                part_of.setdefault(part, r["term"])

    def current_name(term):
        n = _norm(term)
        if n in name_of:
            return name_of[n]
        for part in n.split(" / "):
            if part in part_of:
                return part_of[part]
        return None

    for a in adds:
        name = current_name(a["term"])
        if name:
            a["term"] = name

    kept, dropped, seen = [], [], set()
    for a in adds:  # newest first, so a re-added word counts once, at its newest add
        key = a["term"].strip().lower()
        if not still_in_dictionary(a["term"]):
            dropped.append(a["term"])
        elif key not in seen:
            seen.add(key)
            kept.append(a)
    if dropped:
        print(f"Ignored {len(dropped)} added word(s) no longer in the dictionary: {dropped}")

    # --- Every dated word, for the time-based charts ---
    # Words added after BASELINE_DATE are dated by their commit, or by the Discord message that coined them
    # if that is earlier (the bot sometimes saved a word days after it was posted). Older words get their date from
    # Word_Dates.json (found in the Discord channel by the bot's !scanhistory, or entered by hand).
    word_dates = {}
    dates_path = os.path.join(os.path.dirname(__file__), "..", "Word_Dates.json")
    if os.path.exists(dates_path):
        with open(dates_path, encoding="utf-8") as f:
            word_dates = json.load(f).get("words", {})

    # The saved dates and message links are stored under each word's name. If a word was renamed since,
    # this finds its current name, so a rename never loses its date or link.
    def resolve_name(term):
        name, since = term.strip(), ""
        for _ in range(20):
            if _norm(name) in name_of:
                return name_of[_norm(name)]
            nxt = min((x for x in renames if x[0] > since and _norm(x[1]) == _norm(name)), default=None)
            if not nxt:
                break
            since, name = nxt[0], nxt[2]
        return current_name(name) or term

    # exact names go last, so they win over an old name that leads to the same word
    word_dates = {resolve_name(t): info for t, info in
                  sorted(word_dates.items(), key=lambda kv: _norm(kv[0]) in name_of)}

    # The Discord message that coined each word, for its date and the small link on its wiki page.
    # Older words are in Word_Dates.json, others in Message_Links.json (found by the bot's !findlinks or by
    # hand), and new ones in Entry_Messages.json, which is read from GitHub directly because the bot saves it
    # a moment after the word itself (so the newest word's link isn't missed).
    message_ids = {}   # word in lowercase -> "message id", or "channel id/message id" outside the dictionary channel
    for term, info in word_dates.items():
        if info.get("message_id"):
            message_ids[term.strip().lower()] = info["message_id"]
    links_path = os.path.join(os.path.dirname(__file__), "..", "Message_Links.json")
    if os.path.exists(links_path):
        with open(links_path, encoding="utf-8") as f:
            for term, mid in json.load(f).get("words", {}).items():
                message_ids.setdefault(resolve_name(term).strip().lower(), mid)
    try:
        for mid, term in sorted(json.loads(fetch_dictionary_file("Entry_Messages.json")).items(), key=lambda x: int(x[0])):
            message_ids.setdefault(resolve_name(term).strip().lower(), mid)   # the oldest message wins
    except Exception as e:
        print(f"Could not read Entry_Messages.json, so newer words get no Discord link: {e}")

    moved = 0
    for a in kept:
        mid = message_ids.get(a["term"].strip().lower())
        if not mid or a["date"] <= BASELINE_DATE:
            continue
        # a Discord message id contains the exact time the message was posted
        posted = datetime.fromtimestamp(((int(mid.split("/")[-1]) >> 22) + 1420070400000) / 1000, tz=CENTRAL)
        saved = datetime.fromisoformat(a["timestamp"].replace("Z", "+00:00"))
        ts = posted.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%SZ")
        if posted < saved and to_central_date(ts) > BASELINE_DATE:
            moved += to_central_date(ts) != a["date"]
            a["timestamp"], a["date"] = ts, to_central_date(ts)
    print(f"{moved} word(s) dated by an earlier day than the bot saved them, from their Discord message")
    dated_all = [a for a in kept if a["date"] > BASELINE_DATE]
    have = {a["term"].strip().lower() for a in dated_all}
    current_primary = {r["term"].strip().lower() for r in raw_rows if r["primary"]}
    for term, info in word_dates.items():
        if info.get("timestamp") and term.strip().lower() not in have and term.strip().lower() in current_primary:
            dated_all.append({"date": to_central_date(info["timestamp"]), "term": term, "timestamp": info["timestamp"]})
            have.add(term.strip().lower())
    dated_all.sort(key=lambda a: a["timestamp"])   # oldest first
    chart_start = dated_all[0]["date"] if dated_all else BASELINE_DATE

    additions_by_day_all = Counter(a["date"] for a in dated_all)  # used for cumulative growth
    additions_by_day = additions_by_day_all
    # oldest first, so "last N words" on the page really are the newest N
    added_terms_timeline = [{"date": a["date"], "term": a["term"]} for a in dated_all]

    # When words get coined: counts by weekday (Monday first) and hour, in Central time.
    coinage_heatmap = [[0] * 24 for _ in range(7)]
    coinage_terms = {}   # "weekday,hour" -> the words coined then, so the page can search them on click
    for a in dated_all:
        dt = datetime.fromisoformat(a["timestamp"].replace("Z", "+00:00")).astimezone(CENTRAL)
        coinage_heatmap[dt.weekday()][dt.hour] += 1
        coinage_terms.setdefault(f"{dt.weekday()},{dt.hour}", []).append(a["term"])
    latest_word_term = kept[0]["term"] if kept else None
    latest_word_timestamp = to_central_datetime_str(kept[0]["timestamp"]) if kept else None
    additions_series = [
        {"date": d, "count": n} for d, n in sorted(additions_by_day.items())
    ]

    # ONE prediction, made here. It goes into stats.json (the page shows this
    # exact word) and into Zoogliography.txt. A failure while saving to the
    # txt must never stop the stats from being built.
    # Each alternate spelling ("a / b") is its own word for the guess.
    spellings = split_spellings(all_terms)
    zoog_main, zoog_extra, saved = fetch_zoog_state()
    zoog_main = split_spellings(zoog_main)
    # Avoid EVERYTHING in the Zoogliography: main list, all autozoogs, rejected.
    zoog_words = zoog_main + split_spellings(zoog_extra)
    # Rejected guesses are only dropped if identical to a real word or main-list zoog.
    known_norm = {_norm_term(t) for t in [*spellings, *zoog_main] if _norm_term(t)}
    seed_key = f"{total_entries}|{latest_word_term}"
    rejected_words = {}  # guesses thrown out for being too similar -> the word each was too close to
    # Rejected guesses added for the newest dictionary entry (the page shades these).
    latest_rejected = []
    predicted_english_word = ""
    if saved and len(saved) >= 3 and saved[0] == seed_key and (saved[1] or saved[2]):
        # Same dictionary as the last run: keep the words already made for it.
        predicted_word, predicted_nonsense_word = saved[1], saved[2]
        latest_rejected = list(saved[3]) if len(saved) > 3 and isinstance(saved[3], list) else []
        predicted_english_word = saved[4] if len(saved) > 4 else ""
    else:
        predicted_word = predict_next_word(
            spellings, f"all|{seed_key}", avoid=zoog_words, rejected=rejected_words
        )
        # Nonsense: same idea, but only 2 letters of memory, so it is looser.
        # It also keeps clear of the new normal word.
        predicted_nonsense_word = predict_next_word(
            spellings, f"nonsense|{seed_key}", order=2,
            avoid=[*zoog_words, predicted_word] if predicted_word else zoog_words, rejected=rejected_words
        )
    # English: the letter patterns come from the Scrabble list instead of the dictionary.
    # A failure here must never stop the stats from being built.
    scrabble_set = fetch_scrabble_words()
    predicted_english_sources = []
    try:
        real_words = sorted(w.lower() for w in scrabble_set)
        if not predicted_english_word:
            predicted_english_word = predict_english_word(
                real_words, f"english|{seed_key}",
                avoid=[*spellings, *zoog_words, *filter(None, [predicted_word, predicted_nonsense_word])],
                rejected=rejected_words
            )
        if predicted_english_word:
            predicted_english_sources = english_sources(predicted_english_word, real_words)
    except Exception as e:
        print(f"English prediction failed: {e}", file=sys.stderr)
    try:
        latest_rejected += [w for w in rejected_words if w not in latest_rejected]
        pool = _originals([*spellings, *zoog_main])
        update_zoogliography(predicted_word, predicted_nonsense_word, rejected_words, known_norm, seed_key, latest_rejected,
                             match_for=lambda w: closest_match(w, pool), english_word=predicted_english_word)
    except Exception as e:
        print(f"Zoogliography update failed: {e}", file=sys.stderr)

    # --- Cumulative growth series, anchored to the real current total ---
    # (see the long note in git history: the baseline is solved backward
    # from today's real total so the chart always ends on Total Entries)
    # The chart starts the day before the first dated word, with the words that have no date at all.
    effective_baseline = total_entries - sum(additions_by_day_all.values())
    start_day = (datetime.fromisoformat(chart_start) - timedelta(days=1)).strftime("%Y-%m-%d")

    running_total = effective_baseline
    cumulative_series = [{"date": start_day, "total": effective_baseline}]
    for d, n in sorted(additions_by_day_all.items()):
        running_total += n
        cumulative_series.append({"date": d, "total": running_total})

    def first_letter_key(term):
        for ch in sort_key_ignore_punct(term):
            if ch.isalpha():
                return ch.upper()
        return None

    letter_counts = dict(sorted(Counter(
        k for k in (first_letter_key(t) for t in all_terms) if k
    ).items()))

    def word_len(t):
        return len(sort_key_ignore_punct(t).replace(", the", ""))

    words_by_length_asc = sorted(all_terms, key=word_len)

    # First match wins if the raw text has duplicate lines for the same term.
    parsed_by_lower = {}
    for r in raw_rows:
        parsed_by_lower.setdefault(r["term"].lower(), r)

    def build_row(t, e):
        if not e or not e["sections"]:
            return {"term": t, "pos": "(no pos)", "pos_list": ["(no pos)"], "tags": [],
                    "definition": "(definition not parsed -- see raw file)",
                    "senses": [], "pronunciation": "", "etymology": "", "related": {}}
        senses, pos_list, tags = [], [], []
        for s in e["sections"]:
            labels, stags = _split_pos(s["pos"])
            senses.append({"pos": ", ".join(labels) or "(no pos)", "defs": s["defs"]})
            for p in labels:
                if p not in pos_list:
                    pos_list.append(p)
            for tg in stags:
                if tg not in tags:
                    tags.append(tg)
        if not pos_list:
            pos_list = ["(no pos)"]
        lines = []
        for s in senses:
            if len(senses) > 1:
                lines.append(f"[{s['pos']}]")
            if len(s["defs"]) > 1:
                lines += [f"{i}. {d['text']}" for i, d in enumerate(s["defs"], 1)]
            else:
                lines.append(s["defs"][0]["text"])
        return {"term": t, "pos": " / ".join(pos_list), "pos_list": pos_list, "tags": tags,
                "definition": "\n".join(lines), "senses": senses,
                "pronunciation": e["pronunciation"], "etymology": e["etymology"], "related": e["related"]}

    # A word with several parts of speech is ONE word in total_entries and
    # letter_counts, but is counted under EACH of its parts of speech here.
    rows = []
    pos_counts = Counter()
    for t in all_terms:
        row = build_row(t, parsed_by_lower.get(t.lower()))
        for p in row["pos_list"]:
            pos_counts[p] += 1
        if t.strip().lower() in message_ids:
            row["message_id"] = message_ids[t.strip().lower()]
        rows.append(row)

    definitions_by_length_asc = sorted(rows, key=lambda r: len(r["definition"]))

    # --- Scrabble legality ---
    scrabble_statuses = {t: scrabble_status(t, scrabble_set) for t in all_terms}
    scrabble_counts = Counter(scrabble_statuses.values())
    for row in definitions_by_length_asc:
        row["scrabble"] = scrabble_statuses.get(row["term"], "illegal")

    stats = {
        "latest_version": latest_label,
        "latest_word_term": latest_word_term,
        "predicted_word": predicted_word,
        "predicted_nonsense_word": predicted_nonsense_word,
        "predicted_english_word": predicted_english_word,
        "predicted_english_sources": predicted_english_sources,
        "latest_word_timestamp": latest_word_timestamp,
        "latest_file_content": content,
        "total_entries": total_entries,
        "letter_counts": letter_counts,
        "pos_counts": dict(pos_counts),
        "additions_series": additions_series,
        "coinage_heatmap": coinage_heatmap,
        "coinage_terms": coinage_terms,
        "cumulative_series": cumulative_series,
        "added_terms_timeline": added_terms_timeline,
        "words_by_length_asc": words_by_length_asc,
        "definitions_by_length_asc": definitions_by_length_asc,
        "scrabble_legal_count": scrabble_counts.get("legal", 0),
        "scrabble_normalized_count": scrabble_counts.get("normalized", 0),
        "scrabble_illegal_count": scrabble_counts.get("illegal", 0),
        "scrabble_phrase_count": scrabble_counts.get("phrase", 0),
        "scrabble_both_count": scrabble_counts.get("both", 0),
        "scrabble_source_url": SCRABBLE_SOURCE_URL,
        "scrabble_source_label": SCRABBLE_SOURCE_LABEL,
    }

    out_path = os.path.join(os.path.dirname(__file__), "..", "site", "stats.json")
    with open(out_path, "w") as f:
        json.dump(stats, f, indent=2)

    try:
        write_token_status()   # for the bot's token-expiry DM
    except Exception as e:
        print(f"Token status check failed: {e}")

    # Wrapped recaps for every finished year and NIU semester (see scripts/wrapped.py).
    # A failure here must never stop the stats from being built.
    try:
        from wrapped import build_wrapped
        cats_path = os.path.join(os.path.dirname(__file__), "..", "site", "categories.json")
        with open(cats_path, encoding="utf-8") as f:
            categories = json.load(f).get("categories", [])
        wrapped = build_wrapped(kept, raw_rows, commits, total_entries, BASELINE_DATE, categories,
                                lambda ts: datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(CENTRAL),
                                word_dates)
        with open(os.path.join(os.path.dirname(__file__), "..", "site", "wrapped.json"), "w", encoding="utf-8") as f:
            json.dump(wrapped, f, ensure_ascii=False)
        print(f"Wrapped: {len(wrapped['periods'])} periods")
    except Exception as e:
        print(f"Wrapped failed: {e}", file=sys.stderr)

    # A dense PDF of the whole dictionary, linked from the bottom of the stats page.
    # A failure here must never stop the stats from being built.
    try:
        build_dictionary_pdf(raw_rows, os.path.join(os.path.dirname(__file__), "..", "site", "dictionary.pdf"),
                             latest_label.replace(FILE_PREFIX, "").replace(FILE_EXTENSION, "").strip())
    except Exception as e:
        print(f"Dictionary PDF failed: {e}", file=sys.stderr)

    # One plain word list per word length (lowercase), so the daily word game page
    # only downloads the length it needs.
    wordlist_dir = os.path.join(os.path.dirname(__file__), "..", "site", "wordlist")
    os.makedirs(wordlist_dir, exist_ok=True)
    words_by_len = {}
    for w in scrabble_set:
        if re.fullmatch(r"[A-Z]+", w) and 3 <= len(w) <= 15:
            words_by_len.setdefault(len(w), []).append(w.lower())
    for n, words in words_by_len.items():
        with open(os.path.join(wordlist_dir, f"{n}.txt"), "w") as f:
            f.write("\n".join(sorted(words)))

    # which lengths exist, so the game only picks answers it can check guesses for
    counts = {str(n): len(ws) for n, ws in sorted(words_by_len.items())}
    with open(os.path.join(wordlist_dir, "index.json"), "w") as f:
        json.dump({"counts": counts}, f)
    print(f"Word lists written (length: words): {counts}")

    print(f"Wrote {out_path}: {total_entries} entries, latest={latest_name}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
