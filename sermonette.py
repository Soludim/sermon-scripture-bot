"""Turns what was heard in a sermon into a short written sermonette, using Ollama on this computer."""
import csv
import os
import re

import requests

URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
MODEL = os.getenv("SERMONETTE_MODEL", "llama3.2:3b")
CLEAR = 0.55       # lines Whisper was less sure of than this are left out
PART_WORDS = 1500  # small models lose track of long text, so it takes notes on parts of this size

NOTES = """You take notes on part of a sermon. The text comes from speech recognition, so some words are wrong.

List the 3 to 6 main points the preacher teaches in this part, one short sentence each, starting with "- ".
- Write only what the text says. Never add your own teaching, examples or Bible verses.
- Skip sentences that make no sense, greetings, announcements and instructions to the media team.
- Do not mention church members.
- If nothing is clear, reply with only: NONE"""

WRITE = """You write a short message for the members of a church called {church}, from notes on today's sermon.

Write 120 to 200 words in simple, warm English:
- first line: a short title
- then two or three short paragraphs giving the main message
- then a line starting "Take this with you:" with one sentence to remember
- then a line starting "Think about it:" with one question for the week

Use only what is in the notes. Never add stories, examples, Bible verses or teaching that are not there. \
Do not mention any Bible verse. Do not quote the preacher. No markdown, no emoji. \
Reply with the message only, with no introduction."""


def ask(system, text, longest):
    """Return (answer, None) or (None, problem)."""
    try:
        r = requests.post(f"{URL}/api/chat", timeout=1200, json={
            "model": MODEL, "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}],
            "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": longest}})
        answer = r.json()
    except requests.ConnectionError:
        return None, "I can't reach Ollama. Open the Ollama app on the computer and try again."
    except (requests.RequestException, ValueError):
        return None, "Ollama took too long or stopped. Try again."
    if r.status_code != 200:
        problem = answer.get("error", f"error {r.status_code}")
        if "not found" in problem:
            problem += f". On the computer, run: ollama pull {MODEL}"
        return None, f"Ollama said: {problem}"
    if answer.get("done_reason") == "length":
        return None, "The model rambled on and didn't finish. Try again."
    return re.sub(r"<think>.*?</think>", "", answer["message"]["content"], flags=re.S).strip(), None


def tidy(text):
    """Remove the markdown and introductions small models like to add."""
    lines = [re.sub(r"^#+\s*|\*\*|__", "", line).strip() for line in text.splitlines()]
    while lines and (not lines[0] or re.match(r"(here('s| is)|sure|okay)\b.*:$", lines[0], re.I)):
        lines.pop(0)
    if lines:
        lines[0] = re.sub(r"^title:\s*", "", lines[0], flags=re.I).strip('"“”')
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def write(heard, church, progress=lambda message: None):
    """Return (sermonette, None) or (None, the reason there isn't one)."""
    clear = [text for text, sure in heard if sure >= CLEAR]
    if sum(len(t.split()) for t, _ in heard) < 150:
        return None, "I haven't heard enough of the sermon yet."
    if sum(len(t.split()) for t in clear) < 150:
        return None, "Too little of the sermon was heard clearly to write one honestly. Better sound will fix that."

    parts, size = [[]], 0
    for line in clear:
        if size > PART_WORDS:
            parts.append([])
            size = 0
        parts[-1].append(line)
        size += len(line.split())
    if len(parts) > 1 and size < 150:  # don't take notes on a scrap at the end
        parts[-2:] = [parts[-2] + parts[-1]]

    notes = []
    for i, part in enumerate(parts, 1):
        progress(f"Taking notes, part {i} of {len(parts)}")
        text, problem = ask(NOTES, "SERMON TEXT:\n" + "\n".join(part), 500)
        if problem:
            return None, problem
        notes += [line.strip() for line in text.splitlines() if re.match(r"\s*([-•*]|\d+[.)])\s+\S", line)]
    if len(notes) < 2:
        return None, "I couldn't find enough clear teaching in the transcript to write one honestly."
    progress("Writing it")
    text, problem = ask(WRITE.format(church=church), "NOTES:\n" + "\n".join(notes), 700)
    if problem:
        return None, problem
    text = tidy(text)
    return (text, None) if len(text.split()) >= 40 else (None, "The model didn't write anything usable. Try again.")


def from_report(path):
    """Read [(text, how sure)] back out of a report made with --file."""
    heard = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            line = (row["Heard"], float((row.get("Sure of words") or "70%").rstrip("%")) / 100)
            if not heard or heard[-1] != line:
                heard.append(line)
    return heard
