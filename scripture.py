"""Finds Bible references and quoted verses in transcribed speech."""
import json
import re
import time
from collections import defaultdict, deque
from pathlib import Path

BOOKS = """Genesis|Exodus|Leviticus|Numbers|Deuteronomy|Joshua|Judges|Ruth|1 Samuel|2 Samuel|1 Kings|2 Kings
1 Chronicles|2 Chronicles|Ezra|Nehemiah|Esther|Job|Psalms|Proverbs|Ecclesiastes|Song of Solomon|Isaiah|Jeremiah
Lamentations|Ezekiel|Daniel|Hosea|Joel|Amos|Obadiah|Jonah|Micah|Nahum|Habakkuk|Zephaniah|Haggai|Zechariah|Malachi
Matthew|Mark|Luke|John|Acts|Romans|1 Corinthians|2 Corinthians|Galatians|Ephesians|Philippians|Colossians
1 Thessalonians|2 Thessalonians|1 Timothy|2 Timothy|Titus|Philemon|Hebrews|James|1 Peter|2 Peter|1 John|2 John
3 John|Jude|Revelation""".replace("\n", "|").split("|")

# Other ways people say a book, or ways the speech model may spell it. Add yours here.
ALIASES = {
    "psalm": "Psalms", "proverb": "Proverbs", "song of songs": "Song of Solomon",
    "songs of solomon": "Song of Solomon", "act": "Acts", "acts of the apostles": "Acts",
    "revelations": "Revelation", "roman": "Romans", "hebrew": "Hebrews", "galatian": "Galatians",
    "ephesian": "Ephesians", "philippian": "Philippians", "phillipians": "Philippians",
    "colossian": "Colossians", "habakuk": "Habakkuk", "matthews": "Matthew",
}
NAMES = {b.lower(): b for b in BOOKS} | ALIASES
for _b in BOOKS:
    if _b[0].isdigit() and _b.endswith("ans"):
        NAMES[_b.lower()[:-1]] = _b  # "1 corinthian"

UNITS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
ORDINAL = {"first": "1", "second": "2", "third": "3", "1st": "1", "2nd": "2", "3rd": "3",
           "i": "1", "ii": "2", "iii": "3", "one": "1", "two": "2", "three": "3"}
NUMBERED = {b.split()[1].lower() for b in BOOKS if b[0].isdigit()} | {"corinthian", "thessalonian"}


def normalise(text):
    """'First John chapter four, verse twenty-one' -> '1 john chapter 4 verse 21'"""
    text = re.sub(r"(\d)\s*[-–—]\s*(\d)", r"\1 to \2", text.lower())
    text = re.sub(r"\b(verses?)\s*[,.;?!]", r"\1 | ", text)  # "in these verses, two cases" isn't verse 2
    words = re.findall(r"\d+(?:st|nd|rd)|\d+|[a-z']+|[:|]", text)
    out, i = [], 0
    while i < len(words):
        w = words[i]
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if w in ORDINAL and nxt in NUMBERED:
            out.append(ORDINAL[w]); i += 1; continue
        if w in ("a", "one") and nxt == "hundred":
            n, i = 100, i + 2
            if i + 1 < len(words) and words[i] == "and" and (words[i + 1] in UNITS or words[i + 1] in TENS):
                i += 1
            if i < len(words) and words[i] in TENS:
                n += TENS[words[i]]; i += 1
                if i < len(words) and 0 < UNITS.get(words[i], 0) < 10:
                    n += UNITS[words[i]]; i += 1
            elif i < len(words) and words[i] in UNITS:
                n += UNITS[words[i]]; i += 1
            out.append(str(n)); continue
        if w in TENS:
            n, i = TENS[w], i + 1
            if i < len(words) and 0 < UNITS.get(words[i], 0) < 10:
                n += UNITS[words[i]]; i += 1
            out.append(str(n)); continue
        out.append(str(UNITS[w]) if w in UNITS else w)
        i += 1
    return " ".join(out).replace(" : ", ":")


_names = "|".join(sorted(map(re.escape, NAMES), key=len, reverse=True))
_end = r"(?:\s+(?:to|through|and|until)\s+(?:verse\s+)?(?P<{0}>\d{{1,3}})\b(?!:|\s+(?:{1})\b))?"
REF = re.compile(
    rf"\b(?P<book>{_names})\s+(?:the\s+)?(?:chapter\s+)?(?P<ch>\d{{1,3}})\b"
    rf"(?:(?::|\s+(?:and\s+)?(?:from\s+)?(?:verses?\s+)?)(?P<v>\d{{1,3}})\b{_end.format('to', _names)})?"
    rf"|\bchapter\s+(?P<ch2>\d{{1,3}})\s+(?:and\s+)?(?:from\s+)?verses?\s+(?P<v2>\d{{1,3}})\b{_end.format('to2', _names)}"
    rf"|\bverses?\s+(?P<v3>\d{{1,3}})\b{_end.format('to3', _names)}")


# So "into your hands" matches "into thy hands".
MODERN = dict(pair.split(":") for pair in """thee:you thou:you ye:you thy:your thine:your unto:to hath:has doth:does
shalt:shall art:are wast:was wilt:will hast:have saith:says giveth:gives loveth:loves believeth:believes cometh:comes
maketh:makes knoweth:knows goeth:goes taketh:takes keepeth:keeps seeketh:seeks dwelleth:dwells leadeth:leads
restoreth:restores heareth:hears liveth:lives worketh:works strengtheneth:strengthens honour:honor saviour:savior
favour:favor labour:labor neighbour:neighbor shew:show spake:spoke""".split())


class Bible:
    def __init__(self, path=Path(__file__).parent / "bibles" / "kjv.json"):
        if not Path(path).is_file():
            raise SystemExit(f"Can't find {path}. Move kjv.json into the bibles folder.")
        self.data = {book: [[re.sub(r"\s+([,;:.?!)])", r"\1", v) for v in verses] for verses in chapters]
                     for book, chapters in json.loads(Path(path).read_text(encoding="utf-8")).items()}
        self.index = defaultdict(set)  # three-word phrase -> verses containing it
        for book, chapters in self.data.items():
            for c, verses in enumerate(chapters, 1):
                for v, text in enumerate(verses, 1):
                    for g in self.phrases(text):
                        self.index[g].add((book, c, v))

    @staticmethod
    def phrases(text):
        w = re.findall(r"[a-z]+", text.lower().replace("'", "").replace("’", ""))
        w = [MODERN.get(x, x) for x in w]
        return set(zip(w, w[1:], w[2:]))

    def verses(self, book, ch, start, end):
        chapters = self.data[book]
        if not 1 <= ch <= len(chapters):
            return []
        return [(v, chapters[ch - 1][v - 1]) for v in range(start, end + 1)
                if 1 <= v <= len(chapters[ch - 1])]

    def find_quote(self, text, min_phrases):
        hits = defaultdict(int)
        for g in self.phrases(text):
            found = self.index.get(g, ())
            if len(found) <= 5:  # skip stock phrases like "it came to pass"
                for ref in found:
                    hits[ref] += 1
        heard = self.phrases(text)
        # Accept a long enough stretch of a verse, or the whole of a short one (Psalm 23:1).
        good = {r: n for r, n in hits.items() if n >= min_phrases
                or (n >= 3 and self.phrases(self.data[r[0]][r[1] - 1][r[2] - 1]) <= heard)}
        return max(good, key=good.get) if good else None


class Detector:
    """Feed it speech as it arrives; it returns (book, chapter, start, end) tuples to post."""

    def __init__(self, bible, max_verses=6, repeat_after=900, min_phrases=4, clock=time.time,
                 meaning=None, ask_margin=0.05):
        self.bible, self.max_verses, self.repeat_after = bible, max_verses, repeat_after
        self.min_phrases, self.clock = min_phrases, clock
        self.meaning = meaning           # optional matching by meaning (meaning.py)
        self.ask_margin = ask_margin     # how far below the match level is still worth asking about
        self.suggestion = None           # a near match for a person to approve, or None
        self.suggested = {}
        self.closest = None              # best guess for the last thing heard, posted or not
        self.unfinished = ""
        self.tail = ""                   # unfinished words, in case a reference is split by a pause
        self.recent = deque(maxlen=45)   # last words heard, for spotting quotes
        self.book = self.chapter = None  # so "verse 17" alone works
        self.posted = {}
        self.passage = None              # (book, chapter, last verse, time) while he reads a passage

    def feed(self, text):
        results = []
        heard = f"{self.tail} {normalise(text)}".strip()
        used = 0
        for m in REF.finditer(heard):
            g = m.groupdict()
            if g["book"]:
                self.book, self.chapter = NAMES[g["book"]], int(g["ch"])
                if len(self.bible.data[self.book]) == 1 and not g["v"] and self.chapter > 1:
                    g["v"], self.chapter = g["ch"], 1  # "Jude 24"
            elif g["ch2"]:
                self.chapter = int(g["ch2"])
            start = g["v"] or g["v2"] or g["v3"]
            if not (start and self.book and self.chapter):
                continue
            if g["v3"] and not g["to3"] and m.group().startswith("verses"):
                continue
            used = m.end()
            start = int(start)
            end = int(g["to"] or g["to2"] or g["to3"] or start)
            end = min(max(start, end), start + self.max_verses - 1)
            self._add(results, self.book, self.chapter, start, end)
            self._follow(self.book, self.chapter, end)
        self.tail = " ".join(heard[used:].split()[-12:])

        self.recent.extend(text.split())
        quote = self.bible.find_quote(" ".join(self.recent), self.min_phrases)
        if quote:
            self._add(results, *quote, quote[2])
            self._follow(*quote)
            self.recent.clear()
        reading = self._next_in_passage(text) if not (results or quote) else None
        if reading:
            self._add(results, *reading, reading[2])
            self._follow(*reading)
        self.closest = self._by_meaning(text)
        if self.closest and not (results or reading or quote) and self.closest[1] >= self.closest[2]:
            (book, ch, v), _, _ = self.closest
            self._add(results, book, ch, v, v)
        self.suggestion = None if results or reading or quote else self._near_match()
        if results or self.suggestion:
            self.unfinished = ""  # those words are used up, so keep them out of the next line
        return results

    def _follow(self, book, ch, verse):
        if self.bible.verses(book, ch, verse, verse):
            self.passage = (book, ch, verse, self.clock())

    def _next_in_passage(self, text):
        """While he reads a passage, the next few verses need much less evidence than the rest of the Bible."""
        if not self.passage or self.clock() - self.passage[3] > 1200:
            return None
        book, ch, last, _ = self.passage
        ahead = self.bible.verses(book, ch, last, last + 4)
        if re.search(r"\bnext verse\b", text.lower()) and len(ahead) > 1:
            return book, ch, ahead[1][0]
        best, most = None, 0
        for heard in (text, f"{self.unfinished} {text}"):
            phrases = self.bible.phrases(heard)
            for v, words in ahead:  # includes the last verse, so repeating it isn't taken for the next one
                shared = len(phrases & self.bible.phrases(words))
                if shared > most:
                    best, most = v, shared
        if most >= 3:
            return book, ch, best
        if self.meaning and len(text.split()) >= 5 and len(ahead) > 1:
            v, score = self.meaning.best_of(text, [(book, ch, v) for v, _ in ahead])
            if score >= self.meaning.threshold - 0.05:
                return v
        return None

    def _near_match(self):
        if not self.closest:
            return None
        ref, score, needed = self.closest
        if needed > self.meaning.threshold:
            return None  # near matches to lesser-known verses are nearly always wrong
        if not needed - self.ask_margin <= score < needed:
            return None
        now, never = self.clock(), float("-inf")
        if now - max(self.posted.get(ref, never), self.suggested.get(ref, never)) <= self.repeat_after:
            return None
        self.suggested[ref] = now
        return ref

    def approve(self, ref):
        """Record that a person approved this verse. False if it has gone out already."""
        now = self.clock()
        if now - self.posted.get(ref, float("-inf")) <= self.repeat_after:
            return False
        self.posted[ref] = now
        return True

    def _by_meaning(self, text):
        if not self.meaning:
            return None
        sentences = [x for x in re.split(r"(?<=[.?!])\s+", text.strip()) if x]
        if not sentences:
            return None
        # A pause can split a sentence in two (and Whisper still adds a full stop),
        # so also try it joined to what came before.
        tries = sentences + ([f"{self.unfinished} {sentences[0]}"] if self.unfinished else [])
        self.unfinished = " ".join(sentences[-1].split()[-25:])
        # A verse is often only part of a longer sentence, so try the parts between commas too.
        tries += [c for x in sentences if "," in x for c in re.split(r"[,;:]\s+(?:but |and |so |because )?", x)
                  if len(c.split()) >= 5]
        found = [self.meaning.closest(t) for t in tries if len(t.split()) >= 4]
        return max(found, key=lambda f: f[1] - f[2], default=None)

    def _add(self, results, book, ch, start, end):
        now = self.clock()
        found = [v for v, _ in self.bible.verses(book, ch, start, end)]
        if any(now - self.posted.get((book, ch, v), float("-inf")) > self.repeat_after for v in found):
            for v in found:
                self.posted[book, ch, v] = now
            results.append((book, ch, found[0], found[-1]))
