"""Picks out key statements from a sermon and turns them into images to share."""
import io
import re
import time
from pathlib import Path

HERE = Path(__file__).parent / "cards"
WIDTH, HEIGHT = 1080, 1920  # WhatsApp status size
GOLD, CREAM, SOFT = "#e9c46f", "#fdf8ec", "#a9bdd3"
LONGEST = 260  # letters that still read well on a card

FILLER = re.compile(r"\b(amen|hallelujah|praise god|praise the lord|somebody say|say after|turn (to|with)|open your|"
                    r"verse|chapter|let'?s|let us (read|go|look)|are you (here|there|with)|can you|the screen|"
                    r"you know what|clap|neighbou?r|microphone|good morning)\b", re.I)
WEIGHTY = re.compile(r"\b(god|jesus|christ|lord|holy spirit|faith|grace|prayer|pray|love|sin|heaven|kingdom|blood|"
                     r"redeem\w*|redemption|salvation|saved|word|purpose|destiny|power|life|heart|truth|glory|cross|hope)\b", re.I)
CONTRAST = re.compile(r"\b(not|never|but|until|unless|because|if|when|without|only|more than|no one|nobody)\b", re.I)
WEAK_START = re.compile(r"^(and|so|now|but|okay|ok|yeah|yes|then|or|that'?s|it'?s|this|these|those|he|she|they|alright)\b", re.I)


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]


def key_statements(heard, bible, count=5, skip=()):
    """Best candidates from [(text, how sure Whisper was)]. A person still chooses."""
    said, best = [], {}
    for text, sure in heard:
        said += [(s, sure) for s in sentences(text)]
    words_of = [set(re.findall(r"[a-z']{4,}", s.lower())) for s, _ in said]
    for i, (s, sure) in enumerate(said):
        size = len(s.split())
        if (not 6 <= size <= 40 or len(s) > LONGEST or sure < 0.5 or s[-1] not in ".!" or s.endswith("..")
                or FILLER.search(s) or s in skip or bible.find_quote(s, 4)):
            continue
        score = 3 * sure + min(2, len(WEIGHTY.findall(s))) + (1 if CONTRAST.search(s) else 0)
        score += (1 if 8 <= size <= 24 else 0) - (1.2 if WEAK_START.search(s) else 0)
        mine = words_of[i]
        if len(mine) >= 3 and any(j != i and len(mine & w) >= 0.7 * len(mine) for j, w in enumerate(words_of)):
            score += 1.5  # he said it more than once
        best[s] = max(score, best.get(s, 0))
    return sorted(best, key=best.get, reverse=True)[:count]


def wrap(draw, words, font, width):
    lines, line = [], ""
    for w in words:
        test = f"{line} {w}".strip()
        if line and draw.textlength(test, font=font) > width:
            lines.append(line)
            line = w
        else:
            line = test
    return lines + [line]


def balance(draw, words, font, width):
    """Same number of lines, but as even as possible, so no word is left alone at the end."""
    lines = wrap(draw, words, font, width)
    low, high = width * 0.4, width
    while high - low > 8:
        mid = (low + high) / 2
        trial = wrap(draw, words, font, mid)
        if len(trial) == len(lines) and max(draw.textlength(x, font=font) for x in trial) <= width:
            high = mid
        else:
            low = mid
    return wrap(draw, words, font, high)


def face(text, usual):
    """The usual font, or one that has the Twi letters when they're needed."""
    return str(HERE / ("NotoSerif-SemiBold.ttf" if re.search("[ɛɔƐƆʼ]", text) else usual))


def make_card(text, byline="", church="THE COMPANY", date=None):
    """Return the finished card as JPEG bytes."""
    from PIL import Image, ImageDraw, ImageFont
    text = " ".join(text.split()).replace("'", "’")
    text = re.sub(r'"([^"]*)"', r"“\1”", text)

    # Deep navy, slightly lighter behind the logo.
    column = Image.new("RGB", (1, HEIGHT))
    top, bottom = (14, 41, 77), (4, 13, 28)
    for y in range(HEIGHT):
        t = min(1, y / (HEIGHT * 0.75))
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    card = column.resize((WIDTH, HEIGHT))
    draw = ImageDraw.Draw(card)

    logo = Image.open(HERE / "logo.png").convert("RGBA")
    logo.thumbnail((500, 500), Image.LANCZOS)
    card.paste(logo, ((WIDTH - logo.width) // 2, 200), logo)

    # The statement, as large as fits between the logo and the name.
    area_top, area_bottom, width = 200 + logo.height + 70, 1500, 900
    for size in range(100, 35, -2):
        font = ImageFont.truetype(face(text, "Spectral-SemiBold.ttf"), size)
        step = round(size * 1.24)
        lines = balance(draw, text.split(), font, width)
        if len(lines) * step <= area_bottom - area_top and max(draw.textlength(x, font=font) for x in lines) <= width:
            break
    y = area_top + (area_bottom - area_top - len(lines) * step) // 2 + step // 2
    for line in lines:
        draw.text((WIDTH / 2, y), line, font=font, fill=CREAM, anchor="mm")
        y += step

    draw.line([(WIDTH / 2 - 60, 1560), (WIDTH / 2 + 60, 1560)], fill=GOLD, width=3)
    name = ImageFont.truetype(face(church, "Marcellus.ttf"), 54)
    gap = 8
    x = (WIDTH - sum(draw.textlength(c, font=name) + gap for c in church) + gap) / 2
    for c in church:
        draw.text((x, 1625), c, font=name, fill=GOLD, anchor="lm")
        x += draw.textlength(c, font=name) + gap
    small = ImageFont.truetype(face(byline, "Marcellus.ttf"), 34)
    date = date or f"{int(time.strftime('%d'))} {time.strftime('%B %Y')}"
    draw.text((WIDTH / 2, 1695), f"{byline}  |  {date}" if byline else date, font=small, fill=SOFT, anchor="mm")

    out = io.BytesIO()
    card.save(out, "JPEG", quality=93, subsampling=0)
    return out.getvalue()
