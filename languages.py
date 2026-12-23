"""Other Bible translations, read from the bibles folder."""
import json
from pathlib import Path

FOLDER = Path(__file__).with_name("bibles")


class Translation:
    def __init__(self, code, name, version, credit="", aliases=(), books=None, english=None):
        self.code, self.name, self.version, self.credit = code, name, version, credit
        self.words = {code, name.lower(), *(a.lower() for a in aliases)}
        self.books, self.english = books, english

    def book(self, english_name):
        name = english_name if self.english else self.books[english_name]["name"]
        return "Psalm" if name == "Psalms" else name

    def verses(self, book, ch, start, end):
        """[(number, text)]. A number can be "19-21" where the translation joins verses together."""
        if self.english:
            return self.english.verses(book, ch, start, end)
        chapters = self.books[book]["chapters"]
        if not 1 <= ch <= len(chapters):
            return []
        text, found = chapters[ch - 1], []
        v = max(1, start)
        while v > 1 and v <= len(text) and text[v - 1] == 0:
            v -= 1  # asked for the middle of a joined verse
        while v <= min(end, len(text)):
            last = v
            while last < len(text) and text[last] == 0:
                last += 1
            if text[v - 1]:
                found.append((v if last == v else f"{v}-{last}", text[v - 1]))
            v = last + 1
        return found

    def title(self, ref):
        book, ch, start, end = ref
        return f"{self.book(book)} {ch}:{start}" + (f"-{end}" if end > start else "")


class Languages:
    def __init__(self, bible):
        self.all = {"english": Translation("english", "English", "KJV", aliases=["en", "eng", "kjv"], english=bible)}
        for path in sorted(FOLDER.glob("*.json")):
            if path.stem == "kjv":
                continue  # the English one, already loaded
            d = json.loads(path.read_text(encoding="utf-8"))
            self.all[path.stem] = Translation(path.stem, d["name"], d["version"], d["credit"], d["aliases"], d["books"])

    def find(self, word):
        """Codes for a word: one language, or everything for "both"."""
        word = word.lower().strip(" .,()")
        if word == "both":
            return list(self.all)
        return next(([code] for code, t in self.all.items() if word in t.words), None)

    def split(self, text):
        """'John 3:16 twi' -> ('John 3:16', ['twi']). No language named -> (text, None)."""
        words = text.split()
        for at in (-1, 0):
            if words and (found := self.find(words[at])):
                del words[at]
                if words and words[-1].lower() == "in":
                    words.pop()
                return " ".join(words), found
        return text.strip(), None

    def blocks(self, ref, codes):
        """[(title, version, verses)] for each language that has this passage. Falls back to English."""
        found = []
        for code in codes:
            t = self.all[code]
            verses = t.verses(*ref)
            if verses:
                found.append((t.title(ref), t.version, verses))
        return found or self.blocks(ref, ["english"])

    def names(self, codes):
        return " and ".join(self.all[c].name for c in codes)
