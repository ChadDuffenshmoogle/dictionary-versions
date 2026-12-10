# dictionary-versions

Home of the UNICYCLIST DICTIONARY: the dictionary file, its word lists, and the code that builds its website.

## Files

- `UNICYCLIST DICTIONARY.txt` is the dictionary itself. The first line holds its version (v + the number of words), and the Discord bot and the wiki editor both save changes straight into it. Entries are alphabetized ignoring punctuation (a leading `*` or `'`, an apostrophe inside like `p'pmpic`) but not spaces, and a leading "the" moves to the end.
- `Zoogliography.txt` is the list of zoogs, plus the predicted next word, nonsense word, and rejected guesses written by the stats script. When a zoog gets coined as a real word, the bot removes it from every section automatically.
- `178,691 Scrabble Legal Words.txt` is the Scrabble word list used for legal-word checks and the word games.
- `Entry_Messages.json` remembers which Discord message added which word, so editing the message can update the word.
- `nudge_state.json` is the bot's reminder state.

## Folders

- `site/` is the GitHub Pages website: the stats page (`index.html`), the Wiktionary-style page with editing (`wiktionary.html`), the games (`wordle.html`, `connections.html`, `strands.html`, `crossword.html`), and their data files. `crosswords.json` is the mini crossword archive.
- `scripts/generate_stats.py` builds `site/stats.json`, the word game lists, and the printable dictionary PDF (7 × 9.5 in, two columns, Webster-style entries with pronunciations, etymologies, examples with the word in bold, and clickable links to other entries).
- `scripts/make_crossword.py` tries to make the day's mini crossword: a square grid from 3×3 to 10×10 where every letter is in an across and a down word. If none fits, that day has no puzzle. Puzzles go in `site/crosswords.json` and open at `crossword.html#YYYY-MM-DD`.
- `.github/workflows/dictionary-stats.yml` runs the stats script and publishes the site whenever something is pushed to `main`. The crossword script runs only on the daily schedule (just after midnight Central) or a manual run.
- `archive/` holds the old numbered versions (`UNICYCLIST DICTIONARY v1.2.N.txt`) from before the dictionary became a single file.

## History

Every change to the dictionary is a commit, so any earlier version can be seen from the History button on `UNICYCLIST DICTIONARY.txt` (older ones are also in `archive/`).
