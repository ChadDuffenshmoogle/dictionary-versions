# The Unicyclist Dictionary

A dictionary of made-up words, built together in Discord. This repo holds the dictionary itself and the website that goes with it.

**Website:** https://cyclexicon.is-cool.dev/

---

## 1. Add a new word (in Discord)

Post the word in the Unicyclist dictionary channel using this format:

```
word (n.) - what the word means
```

- The part in parentheses is the part of speech:

  | Meaning | You can type (the **bold** one is what gets saved) |
  |---|---|
  | noun | **`n.`**, `noun` |
  | proper noun | **`p.n.`**, `proper noun`, `prop. n.` |
  | verb | **`v.`**, `verb` |
  | adjective | **`adj.`**, `adjective`, `a.` |
  | adverb | **`adv.`**, `adverb` |
  | expression | **`expr.`**, `expression`, `exp.`, `idiom` |
  | interjection | **`inter.`**, `interjection`, `interj.`, `int.` |
  | acronym | **`acr.`**, `acronym`, `acro.` |
  | abbreviation | **`abbr.`**, `abbreviation` |
  | onomatopoeia | **`ono.`**, `onomatopoeia` |
  | pronoun | **`pron.`**, `pronoun` |
  | preposition | **`prep.`**, `preposition` |
  | conjunction | **`conjunction`**, `conj.` |

  Capital letters, periods and spaces don't matter (`N`, `n` and `n.` are the same). Anything not in the chart, like `suff.` or `mass n.`, is saved exactly as typed. For more than one, put a comma, slash or plus sign between them: `adv., abbr.`
- There must be a space before the `(` and a space, dash, space (` - `) after the `)`.

The bot reacts with ✅ when the word is saved, or ❌ with a reason if something went wrong (for example, the word already exists).

**Extras you can add** (each on its own line):

```
Etymology: from "flarm" + "Thursday"
Pronunciation: /flɑɹmz.deɪ/
flarmsday (n.) - the Thursday after a flarm
- Example: "We always eat breakfast tacos on Flarmsday."
```

- More than one spelling? Separate them with a space, slash, space: `greecoy / greekoy (n.) - ...`
- Every kind of line you can add, and all the ways to type it:

  | To add | You can type (the **bold** one is what gets saved) |
  |---|---|
  | An example | **`- Example:`**, `Example:`, `Examples:`, `Ex:`, or just a sentence in quotation marks or *italics* |
  | Another meaning | **`2.`**, `+ another meaning` |
  | Another part of speech | **`word (v.) -`**, `(v.) - meaning` |
  | An etymology | **`Etymology:`**, `Etymol:`, `Etym:`, `Ety:` |
  | A pronunciation | **`Pronunciation:`**, `Pron:`, `Pr:` |
  | Synonyms | **`Synonyms:`**, `Synonym:`, `Synon:`, `Syn:`, `Syns:`, `Same as:`, `Same:`, `AKA:` |
  | Antonyms | **`Antonyms:`**, `Antonym:`, `Anton:`, `Ant:`, `Ants:`, `Opp:`, `Opps:`, `Opposite:`, `Opposites:`, `Opposite of:` |
  | Derived terms | **`Derived Terms:`**, `Derived Term:`, `Derived Words:`, `Derived Forms:`, `Derived:`, `Derivatives:`, `Deriv:`, `Der:`, `Der. terms:`, `DT:` |
  | Related words | **`See Also:`**, `See:`, `SA:`, `Cf:`, `Cross-reference:`, `Cross-ref:`, `Xref:`, `Compare:`, `Related:`, `Related to:`, `Related terms:` |

  Capital letters don't matter. Etymology and most of the related-word names also work with a period instead of the colon (`Syn. flarm`).

## 2. Fix a word you already added

**Edit your original Discord message.** The bot updates the entry to match, then shows ✅ for a few seconds. Anything other people added to the word stays. This works for words added after message editing was supported. Older words have to be fixed on the website (see section 5).

### Add to anyone's word

**Reply to the Discord message that coined the word** (the wiki page has a small link to it) with one or more of these lines:

| Type this | To add |
|---|---|
| `Ex: a sentence` | An example (`Ex 2:` puts it under meaning 2) |
| `+ another meaning` | A new meaning |
| `(v.) - a meaning` | A meaning as another part of speech |
| `Syn:` `Ant:` `Derived:` `See also:` | Related words |
| `Etym:` or `Pron:` | An etymology or pronunciation, only if it has none yet |

✅ means it was added. A reply never changes or deletes what's already there. If the message coined more than one word, put the word you mean on the first line. Edit your reply to change what it added, or delete it to undo it. Replies from before December 30, 2026 have to be fixed on the wiki.

## 3. Zoogs: words without a meaning yet

A **zoog** is a word someone thought of but hasn't defined. They're kept in the Zoogliography.

| To do this | Post this in Discord |
|---|---|
| Save a zoog | `zoog: blorbington` |
| Save related zoogs together | `zoog: blorb / blorbington` |
| Remove a zoog | `dezoog: blorbington` |

When someone coins a word that's in the Zoogliography, the bot adds it to the **Former Zoogs** category on the wiki, removes it from the Zoogliography automatically and posts a short "de-zooged!" message that disappears after a few seconds.

## 4. Bot commands

| Command | What it does |
|---|---|
| `!help` | Shows all commands and entry formats |
| `!random` | A random entry (`!random zoog` for a random zoog) |
| `!search word` | Finds words containing "word" (`-d` searches definitions, `-a` searches both) |
| `!stats` | Dictionary statistics |
| `!streak` | How many days in a row a word has been added |
| `!getversion` | Sends the current dictionary file |
| `!getzoogs` or `!zoogliography` | Sends the current Zoogliography file |
| `!wordcloud`, `!letterheatmap`, `!alphabarchart` | Fun charts |

Every 100th word gets a celebration reply from the bot (a heading "🎉 *word* is the 1,700th Unicyclist Dictionary entry!" plus how long the last hundred took and the next stop), and every 500th word gets a shiny gold celebration image instead. Every 25 days in a row with a new word gets a reply too, with the streak's stats. Admins can preview all three with `!testmilestone`.

The bot also celebrates the dictionary's birthday every **April 17 at 9:09 AM CT**, the moment the first word, *forbonk*, was coined in 2024. It replies to the original forbonk message with "Happy 3rd birthday unicyclist dictionary!!!!!!" (the number goes up each year).

## 5. The website

| Page | What's there |
|---|---|
| **Stats** (home page) | Word counts, charts (including a heatmap of the days and hours words get coined), fun facts, a link to the printable PDF dictionary, and buttons for the games |
| **Wiki** | Every entry, like a Wiktionary page. Search, browse by category, and click words inside definitions to jump to them |
| **Wordle / Connections / Strands / Mini Crossword** | Daily games made from the dictionary's own words |

**Editing on the wiki:** open an entry and click **[edit]**. The first time, it asks for the editors' password. Changes save straight into the dictionary. You can also add words to **categories** and to **Editor's Picks** from an entry's page.

**Categories:** custom groups of related words, like "Food-Related" or "Law Firms". A new category should have at least 4 words. There are also hidden letter-pattern categories (like "Five Consonants in a Row") that fill themselves in automatically and show up in the puzzles.

**Mini Crossword:** its button appears on the home page once at least one puzzle exists. The site tries to build a new crossword every day just after midnight (Central time). Only full grids count, so some days have no puzzle. Words added since the last try get tried first. When a puzzle is made, the bot announces it in Discord at 6 AM with a link. Past puzzles are in the archive at the bottom of the page.

**Unicyclist Wrapped** (`wrapped.html`, not linked from the home page on purpose, so share the link): a recap of every finished year and NIU semester (Fall, Spring and Summer, using NIU's official class dates): how many words were coined, the busiest day, longest streak, longest word, top categories, zoogs and more. Watch it as tap-through **Story** slides or read it all on one **Page**. The last card has a **Copy as image** button that copies a summary picture you can paste anywhere, and on a computer, hovering a word shows its definition. Each recap has its own link, and older ones are in the archive. A new one appears the day after a year or semester ends.

**Put it on your phone:** the site can be installed like an app, with its own home-screen icon. On iPhone, open it in Safari, tap **Share → Add to Home Screen**. On Android, open it in Chrome, tap **⋮ → Add to Home screen** (or **Install app**). Once you've opened it with internet, the wiki, stats and games still work offline, using the newest data your phone saw. On Android (and installed in desktop Chrome), long-press (or right-click) the icon for shortcuts: Random word, Wordle, Connections, Strands.

**Printable dictionary (PDF):** linked from the home page. It's laid out like a Merriam-Webster's: two columns, with pronunciations, etymologies and examples. Words mentioned in a definition are clickable and jump to their own entry. A "How to Use This Dictionary" page after the cover explains the entry layout with a real entry as the example. The PDF viewer's sidebar has A–Z bookmarks for jumping to a letter, and the back cover says "Established April 17, 2024".

## 6. How long until changes show up?

- Discord bot changes save right away.
- The website rebuilds itself after every change, which takes about a minute. If you don't see it, wait a moment and refresh.

---

## For maintainers

- `UNICYCLIST DICTIONARY.txt`: the dictionary. Line 1 is the version (v + word count). Entries are alphabetized ignoring punctuation (but not spaces), with a leading "the" moved to the end. The bot re-sorts the whole file every time a word is added or edited.
- `Zoogliography.txt`: the zoogs, plus autozoogs (predicted words) and rejected predictions, written by the stats script and the bot's `!autozoog`. There are two kinds of autozoog, named by where the spelling comes from: **Unicyclist** (the dictionary) and **English** (the Scrabble word list). Each has a default list and a custom list. Custom means custom letters or a letter overlap other than 4, so the home page's Nonsense words (overlap 2) are in custom Unicyclist. **Metazoogs** have their own list: the bot makes them from the spelling of the other zoogs (`!autozoog zoog`).
- `site/`: the website. `categories.json` is the custom categories, `puzzle-rules.js` the hidden categories, `picks.json` Editor's Picks, `crosswords.json` the crossword archive.
- `scripts/generate_stats.py`: builds the site's stats, the PDF, and `site/wrapped.json` (using `scripts/wrapped.py`). **Each year, add NIU's new semester dates to `NIU_SEMESTERS` in `scripts/wrapped.py`.** `scripts/make_crossword.py`: makes the daily crossword.
- `site/sw.js` + `site/manifest.webmanifest` + `site/icons/`: make the site installable and work offline; the manifest's `shortcuts` list is the icon's long-press menu ("Random word" opens `wiktionary.html#random`, which picks a word) (every page links them in its `<head>`). New pages need the same `<head>` lines; add a page to `CORE` in `sw.js` if it should work offline before it was ever opened.
- `site/token_status.json` (written by `generate_stats.py`): when `ZOOG_WRITE_TOKEN` expires. The bot reads it, checks its own token too, and DMs the owner at 7 days left, 1 day left, and if a token stops working. The wiki's editing token in `locked-token.js` is encrypted, so it can't be checked.
- `.github/workflows/dictionary-stats.yml`: rebuilds and publishes the site on every push to `main`, and runs the crossword once a day.
- `Word_Dates.json`: the date and time each older word was first posted in Discord, found by the bot's admin-only `!scanhistory` command (it reads the whole channel history). Wrapped uses it for words added before Aug 2025. `Word_Dates_Review.json` lists words that were only mentioned, never posted as an entry, with their earliest mentions, for picking a date by hand.
- `Missed_Entries.json`: made by the bot's admin-only `!findmissing`. It lists old Discord posts (before Sep 2025) that look like a word being defined, for words that are in neither the dictionary nor the Zoogliography, with the date (CT) and a link to each message.
- `archive/`: old numbered versions from before the dictionary was a single file. Every change is also in the commit history.
- The Discord bot's code is in the separate `dictionary-bot` repo.
