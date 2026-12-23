"""Add a translation from an eBible.org USFM zip.

python add_bible.py twiasante_usfm.zip twi --name "Asante Twi" --version "Nkwa Asɛm" --credit "© Biblica, CC BY-SA 4.0"

Only add translations whose licence lets you share them.
"""
import argparse
import json
import re
import zipfile
from pathlib import Path

from scripture import BOOKS, Bible

CODES = """GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SNG ISA JER LAM EZK
DAN HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI 2TI
TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV""".split()
HEADING = re.compile(r"\\(?:id|ide|h\d?|toc\w*|toca\w*|mt\w*|ms\w*|mr|s\d?|sr|r|d|sp|rem|cl|cp|cd|imt\w*|is\d?|ip|iot|io\d?|usfm|sts|qa)\b")


def read_book(text):
    """Return (English book name, its own name, {chapter: {verse: text or 0}})."""
    code = re.search(r"\\id\s+(\w{3})", text)
    if not code or code[1].upper() not in CODES:
        return None
    name = re.search(r"\\h\s+(.+)", text) or re.search(r"\\toc2\s+(.+)", text)
    text = re.sub(r"\\(f|fe|x|fig)\s.*?\\\1\*", "", text, flags=re.S)  # footnotes, cross-references, pictures
    text = "\n".join(line for line in text.splitlines() if not HEADING.match(line.strip()))
    text = re.sub(r"\\\+?w\s+([^|\\]*)(?:\|[^\\]*)?\\\+?w\*", r"\1", text)  # word lists
    chapters = {}
    for part in re.split(r"\\c\s+", text)[1:]:
        number = re.match(r"\d+", part)
        verses = chapters.setdefault(int(number[0]), {})
        for piece in re.split(r"\\v\s+", part)[1:]:
            m = re.match(r"(\d+)[a-z]?(?:\s*[-–]\s*(\d+))?[a-z]?\s*(.*)", piece, re.S)
            words = " ".join(re.sub(r"\\\+?\w+\*?", " ", m[3]).replace("~", " ").split())
            words = re.sub(r"\s+([,.;:?!”’»])", r"\1", words)
            first = int(m[1])
            verses[first] = f"{verses.get(first) or ''} {words}".strip()
            for v in range(first + 1, int(m[2] or first) + 1):
                verses[v] = 0
    return BOOKS[CODES.index(code[1].upper())], name[1].strip() if name else None, chapters


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("zip")
    p.add_argument("code", help="short name used in commands, such as twi")
    p.add_argument("--name", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--credit", required=True)
    a = p.parse_args()
    code = a.code.lower()
    if not re.fullmatch(r"[a-z]{2,20}", code) or code in ("english", "kjv", "both"):
        p.error("the code should be 2 to 20 letters, such as twi or ewe")

    kjv, books = Bible().data, {}
    with zipfile.ZipFile(a.zip) as z:
        for item in z.namelist():
            if item.lower().endswith((".usfm", ".sfm")):
                found = read_book(z.read(item).decode("utf-8-sig"))
                if found:
                    book, own_name, chapters = found
                    books[book] = {"name": own_name or book, "chapters": [
                        [chapters.get(c, {}).get(v, "") for v in range(1, max(len(k), *chapters.get(c, {0: 0})) + 1)]
                        for c, k in enumerate(kjv[book], 1)]}
    if not books:
        raise SystemExit("No Bible books found. Use the file from eBible.org that ends in _usfm.zip")
    empty = 0
    for book, chapters in kjv.items():
        mine = books.setdefault(book, {"name": book, "chapters": [[""] * len(k) for k in chapters]})
        empty += sum(mine["chapters"][c][v] == "" for c, k in enumerate(chapters) for v in range(len(k)))
    path = Path(__file__).with_name("bibles") / f"{code}.json"
    path.parent.mkdir(exist_ok=True)
    aliases = [code, a.name, *a.name.split()]
    path.write_text(json.dumps({"name": a.name, "version": a.version, "credit": a.credit, "aliases": aliases,
                                "books": books}, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {path.name}. {empty} of 31102 verses have no text.")
    if empty > 1000:
        print("That's a lot. It may be only part of the Bible, or number its verses differently from the KJV.")


if __name__ == "__main__":
    main()
