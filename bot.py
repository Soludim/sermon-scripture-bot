"""Listens to a sermon and posts the scriptures to Telegram.

python bot.py --chats            show the chat ids your bot can see
python bot.py --hello            send a test verse to your channel
python bot.py --hello-review     send a test approval message to the reviewer
python bot.py --type             type sentences instead of speaking (prints, doesn't post)
python bot.py --file sermon.mp3  run a recording through it and save a report (doesn't post)
python bot.py --card "Some words" make a card and save it as card.jpg, to see the design
python bot.py --sermonette "sermon report.csv"  write a sermonette from a report, to try it out
python bot.py --devices          list microphones / audio inputs
python bot.py --dry-run          listen, but print instead of posting
python bot.py                    go live

Add --screen to show the verses on a projector too (works with --dry-run and --type).
Add --lan as well if another computer runs the projector.
Add --save-audio sermon.wav to keep what the microphone heard, so you can listen back or rerun it with --file.
Add --language twi (or both) to choose what gets posted. English is the default; /language changes it live.
Add --comments to post in the comments under a channel post. It waits until you send /here there.
Add --exact to post only named verses and word-for-word quotes, not verses matched by meaning.
"""
import argparse
import csv
import html
import json
import math
import os
import queue
import re
import sys
import threading
import time
import wave
import webbrowser
from pathlib import Path

import requests

import sermonette
from cards import LONGEST, key_statements, make_card
from languages import Languages
from scripture import BOOKS, Bible, Detector

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT = os.getenv("TELEGRAM_CHAT_ID", "")
CHURCH = os.getenv("CHURCH_NAME", "THE COMPANY")
PREACHER = os.getenv("PREACHER_NAME", "")  # shown on cards if set
REVIEW = os.getenv("TELEGRAM_REVIEW_CHAT_ID", "")  # who gets the Post / Skip buttons
MODEL = os.getenv("WHISPER_MODEL", "small.en")  # base.en is faster, medium.en is more accurate
RATE = 16000
BLOCK = RATE // 10
UPDATES = ["message", "channel_post", "my_chat_member", "callback_query", "inline_query"]
PUBLIC = {"verse": "Look up a verse: /verse John 3:16 twi", "help": "Show what I can do"}
PRIVATE = {"pause": "Stop posting for now", "resume": "Start posting again",
           "post": "Post a verse now: /post John 3:16", "undo": "Delete the last thing I posted",
           "list": "Everything posted since I started",
           "card": "Make a card from something he said", "sermonette": "Write a short sermonette to share",
           "recap": "List today's scriptures to share",
           "next": "Next page on the projector", "back": "Previous page on the projector",
           "clear": "Blank the projector screen",
           "language": "Choose the language I post in",
           "here": "Send this under a post, and I'll post in its comments",
           "main": "Go back to posting in the main channel",
           "stop": "Shut me down completely"}


def telegram(method, wait=15, upload=None, **data):
    if not TOKEN:
        sys.exit("Set TELEGRAM_BOT_TOKEN first.")
    for attempt in range(4):
        try:
            url = f"https://api.telegram.org/bot{TOKEN}/{method}"
            if upload:  # (field, file name, bytes), sent as a form
                form = {k: json.dumps(v) if isinstance(v, (dict, list)) else v for k, v in data.items()}
                r = requests.post(url, data=form, files={upload[0]: upload[1:]}, timeout=60).json()
            else:
                r = requests.post(url, json=data, timeout=wait).json()
        except (requests.RequestException, ValueError) as e:
            # Print only the error type: the full message would contain your token.
            print(f"  network problem ({type(e).__name__}), retrying")
            time.sleep(2 ** attempt)
            continue
        if r.get("ok"):
            return r["result"]
        pause = r.get("parameters", {}).get("retry_after")
        if not pause:
            print("  Telegram said:", r.get("description"))
            return None
        time.sleep(pause)
    print("  gave up on that message")
    return None


def title_of(ref):
    book, ch, start, end = ref
    return f"{'Psalm' if book == 'Psalms' else book} {ch}:{start}" + (f"-{end}" if end > start else "")


def make_post(langs, ref, codes=("english",)):
    parts = []
    for title, version, verses in langs.blocks(ref, codes):
        body = "\n".join((f"<b>{v}</b> " if len(verses) > 1 or "-" in str(v) else "") + html.escape(t) for v, t in verses)
        parts.append(f"{'📖 ' if not parts else ''}<b>{title}</b> ({version})\n\n{body}")
    post = "\n\n".join(parts)
    return post if len(post) <= 4000 or len(codes) == 1 else make_post(langs, ref, codes[:1])


sent = []  # (time, name, message id, verse or None) for everything posted since the bot started


# Where posts go. Empty means nowhere yet: with --comments, until someone sends /here.
target = {"chat_id": CHAT} if CHAT else {}


def publish(method, name, ref=None, **data):
    """Post something for the church to see, and remember it for /list and /undo."""
    where = dict(target)
    if not where:
        print("  not posted: send /here under the post first")
        return None
    message = telegram(method, parse_mode="HTML", **where, **data)
    if not message:
        print(f"  NOT POSTED: {name}")
    if message:
        sent.append((time.strftime("%H:%M"), name, (where["chat_id"], message["message_id"]), ref))
    return message


def send_post(langs, ref, codes=("english",)):
    return publish("sendMessage", title_of(ref), ref, text=make_post(langs, ref, codes))


def look_up(bible, meaning, text, limit=5):
    """Verses for something a person typed: a reference, a chapter, a quote, or an idea."""
    finder = Detector(bible)
    refs = finder.feed(text)
    if refs:
        return refs[:limit]
    if finder.book:  # only a chapter, like "Psalm 23": give the start of it
        found = bible.verses(finder.book, finder.chapter, 1, finder.max_verses)
        return [(finder.book, finder.chapter, 1, found[-1][0])] if found else []
    if meaning and len(text.split()) >= 2:
        return [(b, c, v, v) for (b, c, v), score in meaning.top(text, limit) if score >= 0.45]
    return []


def scripture_list(posts):
    """Today's scriptures in order, with neighbouring verses joined together."""
    chapters = {}
    for _, _, _, ref in posts:
        if ref:
            book, ch, start, end = ref
            chapters.setdefault((book, ch), set()).update(range(start, end + 1))
    lines = []
    for (book, ch), verses in chapters.items():
        groups = []
        for v in sorted(verses):
            if groups and v == groups[-1][1] + 1:
                groups[-1][1] = v
            else:
                groups.append([v, v])
        where = ", ".join(f"{a}-{b}" if b > a else f"{a}" for a, b in groups)
        lines.append(f"{len(lines) + 1}. {'Psalm' if book == 'Psalms' else book} {ch}:{where}")
    return lines


def recap(posts):
    lines = scripture_list(posts)
    if not lines:
        return ""
    date = f"{int(time.strftime('%d'))} {time.strftime('%B %Y')}"
    return f"📖 <b>Scriptures from today's sermon</b>\n{html.escape(CHURCH)}, {date}\n\n" + "\n".join(lines)


def save_history():
    """Keep a running record of every verse posted, for looking back later."""
    verses = [(at, ref) for at, _, _, ref in sent if ref]
    if not verses:
        return
    path = Path(__file__).with_name("history.csv")
    new = not path.exists()
    with open(path, "a", newline="", encoding="utf-8-sig" if new else "utf-8") as f:
        out = csv.writer(f)
        if new:
            out.writerow(("Date", "Time", "Book", "Chapter", "From", "To"))
        out.writerows((time.strftime("%Y-%m-%d"), at, *ref) for at, ref in verses)
    print(f"Saved {len(verses)} verses to history.csv")


class Outbox:
    """Sends to Telegram in the background, so a bad connection can't hold up the sermon."""

    def __init__(self):
        self.jobs = queue.Queue()
        threading.Thread(target=self.work, daemon=True).start()

    def add(self, job, *args):
        self.jobs.put((job, args))

    def work(self):
        while True:
            job, args = self.jobs.get()
            try:
                job(*args)
            except Exception as e:
                print(f"  problem sending to Telegram ({type(e).__name__})")
            self.jobs.task_done()

    def finish(self, seconds=10):
        """Give the last messages a moment to go out."""
        end = time.monotonic() + seconds
        while self.jobs.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.1)


class Assistant:
    """Handles everything people do in Telegram: buttons, commands and inline lookups."""

    def __init__(self, langs, detector, meaning=None, screen=None, codes=("english",)):
        self.langs, self.detector, self.meaning, self.screen = langs, detector, meaning, screen
        self.bible = langs.all["english"].english
        self.codes = list(codes)  # languages being posted
        self.last = None          # the last verse that came up, for "/verse twi" and "/post twi"
        self.done, self.paused = set(), False
        self.stopping, self.stop_asked = False, float("-inf")
        self.closing = None   # when to shut down if nobody answers the recap
        self.heard = []       # (sentence, how sure Whisper was), for making cards
        self.offers = []      # statements shown on buttons
        self.posts = {}       # group id -> {channel post's id in that group: its first words}
        self.drafts = {}      # message id -> what to post if approved

    @staticmethod
    def is_reviewer(chat):
        return bool(REVIEW) and REVIEW in (str(chat.get("id")), f"@{chat.get('username')}")

    @staticmethod
    def is_reviewing_person(user):
        """True if this person is the reviewer, or belongs to the review group."""
        if not REVIEW or not user or user.get("is_bot"):
            return False
        if str(user["id"]) == REVIEW:
            return True
        member = REVIEW.startswith(("-", "@")) and telegram("getChatMember", chat_id=REVIEW, user_id=user["id"])
        return bool(member) and member.get("status") in ("creator", "administrator", "member")

    def notice(self, message):
        """Remember channel posts seen in a group, from the post itself or from comments on it."""
        for m in (message, message.get("reply_to_message") or {}):
            if m.get("is_automatic_forward"):
                known = self.posts.setdefault(message["chat"]["id"], {})
                known.pop(m["message_id"], None)  # so the latest one is last
                words = (m.get("text") or m.get("caption") or "that post").split("\n")[0]
                known[m["message_id"]] = words[:40]

    def go_to(self, chat_id, root, where, topic=False):
        """Send posts to a chat from now on, in the comments under root if there is one."""
        target.clear()
        target["chat_id"] = chat_id
        if topic:
            target["message_thread_id"] = root
        elif root:  # replying to the channel's post is what puts a message in its comments
            target["reply_parameters"] = {"message_id": root}
        self.paused, self.closing = False, None
        print(f"  reviewer: posting {where}")
        return f"📍 Now posting {where}. Send /main to go back to the main channel."

    def post_at_link(self, link):
        """/here with the link of a comment, sent in the review chat."""
        m = re.search(r"t\.me/(?:c/(\d+)|([A-Za-z]\w{3,}))/(\d+)(?:/\d+)?(?:\?(\S+))?", link)
        if not m:
            return "That doesn't look like a message link. In the comments, right-click any comment and choose Copy Message Link."
        chat = telegram("getChat", chat_id=int(f"-100{m[1]}") if m[1] else f"@{m[2]}")
        if not chat:
            return "I can't open that chat. Add me to the group where the comments are, then try again."
        extra = dict(x.split("=", 1) for x in (m[4] or "").split("&") if "=" in x)
        chat_id, root = chat["id"], extra.get("thread") or m[3]
        if chat["type"] == "channel":
            if "comment" not in extra or not chat.get("linked_chat_id"):
                return "That's the link of the channel's post. I need the link of one of the comments under it."
            chat_id, root = chat["linked_chat_id"], extra["comment"]
        if not str(root).isdigit():
            return "I couldn't read that link. Try the link of another comment."
        me = telegram("getChatMember", chat_id=chat_id, user_id=int(TOKEN.split(":")[0])) or {}
        if me.get("status") not in ("administrator", "creator"):
            return ("I'm not an admin in the group where the comments are, so Telegram won't let me reply there. "
                    "Being an admin in the channel isn't enough. Make me an admin in the group, then send the link again.")
        return self.go_to(chat_id, int(root), "in the comments you linked to")

    def post_here(self, message):
        """/here, sent in a group or under a channel post: posts go there from now on."""
        chat = message["chat"]
        if chat["type"] not in ("group", "supergroup"):
            text = "Send /here in the comments under the post. Or copy the link of any comment there and send me /here followed by the link."
        elif not self.is_reviewing_person(message.get("from")):
            print("  /here ignored: it has to come from the reviewer's own account, not an anonymous admin")
            text = "I ignored a /here. It has to come from your own account, not as an anonymous admin or the channel."
        else:
            known = self.posts.get(chat["id"], {})
            replied = message.get("reply_to_message") or {}
            thread = message.get("message_thread_id")
            if message.get("is_topic_message"):
                root = thread
            elif message["text"].split()[1:2] == ["group"]:
                root = None  # "/here group": the group itself, not a post's comments
            elif replied.get("is_automatic_forward"):
                root = replied["message_id"]
            elif thread in known:
                root = thread
            elif known:
                root = list(known)[-1]  # the post people commented on most recently
            else:
                return telegram("sendMessage", chat_id=REVIEW, text=(
                    "I can't tell which post you mean. Reply to the channel's post in the group with /here, or wait for "
                    "someone to comment and send it again. To post in the group itself, send /here group"))
            where = f"in the comments under “{known.get(root, 'that post')}”" if root else f"in {chat.get('title', 'that group')}"
            text = self.go_to(chat["id"], root, where, message.get("is_topic_message"))
            telegram("deleteMessage", chat_id=chat["id"], message_id=message["message_id"])  # tidy up the command
        telegram("sendMessage", chat_id=REVIEW, text=text)

    def ask(self, ref, heard):
        book, ch, v = ref
        code = f"{BOOKS.index(book)}:{ch}:{v}"
        return telegram(
            "sendMessage", chat_id=REVIEW, parse_mode="HTML",
            text=f"❓ Heard: <i>{html.escape(heard[-300:])}</i>\n\n{make_post(self.langs, (book, ch, v, v), self.codes)}",
            reply_markup={"inline_keyboard": [[{"text": "✅ Post", "callback_data": f"post:{code}"},
                                               {"text": "❌ Skip", "callback_data": f"skip:{code}"}]]})

    def project(self, ref, codes=None):
        self.last = ref
        if self.screen:
            self.screen.show(ref, self.langs.blocks(ref, codes or self.codes))

    def read(self, text):
        """'John 3:16 twi' -> (verse, languages). With no verse, it means the last one that came up."""
        text, codes = self.langs.split(text)
        if not text:
            return (self.last if codes else None), codes
        refs = look_up(self.bible, self.meaning, text, 1)
        return (refs[0] if refs else None), codes

    def offer_statements(self):
        """Show a few things he said, to choose one for a card."""
        found = key_statements(self.heard, self.bible, skip=self.offers)
        if not found:
            again = "nothing new since the last list" if self.offers else "nothing clear enough yet"
            return telegram("sendMessage", chat_id=REVIEW, parse_mode="HTML",
                            text=f"There's {again}. You can also type it: /card The words you want")
        first = len(self.offers)
        self.offers += found
        lines = [f"<b>{i}.</b> <code>{html.escape(s)}</code>" for i, s in enumerate(found, 1)]
        buttons = [{"text": str(i), "callback_data": f"say:{first + i - 1}"} for i in range(1, len(found) + 1)]
        return telegram(
            "sendMessage", chat_id=REVIEW, parse_mode="HTML",
            text="Which one should I make a card from?\n\n" + "\n\n".join(lines)
                 + "\n\nIf a word is wrong, tap the sentence to copy it, then send /card with the corrected words.",
            reply_markup={"inline_keyboard": [buttons, [{"text": "Show me others", "callback_data": "say:more"}]]})

    def draft_card(self, text):
        plain, codes = self.langs.split(text) if len(text.split()) <= 8 else (text, None)
        refs = Detector(self.bible).feed(plain) if len(plain.split()) <= 8 else []
        if refs:  # "/card John 3:16 twi" makes a card of the verse
            title, version, verses = self.langs.blocks(refs[0], codes or self.codes)[0]
            text = " ".join(t for _, t in verses)
            byline = f"{title} ({version})"
        else:
            byline = PREACHER
        if len(text) > LONGEST:
            return telegram("sendMessage", chat_id=REVIEW,
                            text=f"That's too long for a card ({len(text)} letters). Keep it under {LONGEST}.")
        words = html.escape(text) if refs else f"“{html.escape(text)}”"
        caption = words + (f"\n\n{html.escape(byline)}" if byline else "")
        message = telegram("sendPhoto", upload=("photo", "card.jpg", make_card(text, byline, CHURCH)), chat_id=REVIEW, caption=caption,
                           parse_mode="HTML", reply_markup=self.choice("draft"))
        if message:
            self.drafts[message["message_id"]] = {
                "name": f"Card: {text[:40]}{'...' if len(text) > 40 else ''}", "method": "sendPhoto",
                "data": {"photo": message["photo"][-1]["file_id"], "caption": caption}}
        return message

    def draft_recap(self):
        text = recap(sent)
        message = text and telegram("sendMessage", chat_id=REVIEW, text=text, parse_mode="HTML",
                                    reply_markup=self.choice("draft"))
        if message:
            self.drafts[message["message_id"]] = {"name": "Recap", "method": "sendMessage", "data": {"text": text}}
        return message

    def draft_sermonette(self, text=None):
        """Write a sermonette (or take one that was typed in) and send it for approval."""
        listed = scripture_list(sent)
        if text is None:
            text, problem = sermonette.write(list(self.heard), CHURCH, lambda m: print(f"  sermonette: {m}"))
            if problem:
                telegram("sendMessage", chat_id=REVIEW, text=problem)
                return None
        title, _, body = text.partition("\n")
        post = f"✍️ <b>{html.escape(title.strip())}</b>\n\n{html.escape(body.strip())}"
        if listed:
            post += "\n\n📖 <b>Scriptures</b>\n" + "\n".join(listed)
        if len(post) > 4000:
            telegram("sendMessage", chat_id=REVIEW, text="That's too long for one Telegram message. Try a shorter one.")
            return None
        message = telegram("sendMessage", chat_id=REVIEW, text=post, parse_mode="HTML", reply_markup=self.choice("draft"))
        if message:
            self.drafts[message["message_id"]] = {"name": "Sermonette", "method": "sendMessage", "data": {"text": post}}
            shown = {(b, c, v) for _, _, _, ref in sent if ref for b, c, v in [(ref[0], ref[1], v) for v in range(ref[2], ref[3] + 1)]}
            extra = [title_of(x) for x in Detector(self.bible, max_verses=50).feed(text)
                     if any((x[0], x[1], v) not in shown for v in range(x[2], x[3] + 1))]
            note = "Read it through before posting. To change it, copy it, fix it, and send /sermonette followed by the new text."
            if extra:
                note = f"⚠️ It mentions {', '.join(extra)}, which I didn't post today. Check that.\n\n" + note
            telegram("sendMessage", chat_id=REVIEW, text=note)
        return message

    def finish_up(self):
        """After /stop: offer the sermonette, or the list of scriptures if there isn't one."""
        try:
            message = self.draft_sermonette() or self.draft_recap()
        except Exception as e:
            print(f"  problem writing the sermonette ({type(e).__name__})")
            message = self.draft_recap()
        if not self.closing:
            return  # someone sent /resume in the meantime
        if message:
            self.closing = time.monotonic() + 300
        else:
            self.shut_down()

    @staticmethod
    def choice(kind):
        return {"inline_keyboard": [[{"text": "✅ Post", "callback_data": f"{kind}:post"},
                                     {"text": "❌ Skip", "callback_data": f"{kind}:skip"}]]}

    def draft_tapped(self, tap, key, action):
        draft = self.drafts.get(key)
        if not draft:
            result = "Already dealt with"
        elif action == "post":
            message = publish(draft["method"], draft["name"], **draft["data"])
            result = f"✅ Posted. {draft['name']}" if message else "Couldn't post it. Try again."
        else:
            result = f"❌ Skipped. {draft['name']}"
        telegram("answerCallbackQuery", callback_query_id=tap["id"], text=result[:190])
        if not draft or result.startswith("Couldn't"):
            return
        del self.drafts[key]
        print(f"  reviewer: {result}")
        telegram("editMessageReplyMarkup", chat_id=REVIEW, message_id=key)  # removes the buttons
        telegram("sendMessage", chat_id=REVIEW, text=result)
        if self.closing and draft["name"] in ("Recap", "Sermonette"):
            self.shut_down()

    def shut_down(self):
        telegram("sendMessage", chat_id=REVIEW, text="🛑 Stopped.")
        print("  reviewer: stopped the bot")
        self.stopping = True

    def set_language(self, codes):
        self.codes = codes
        print(f"  reviewer: posting in {self.langs.names(codes)}")
        return f"Now posting in {self.langs.names(codes)}."

    def tapped(self, tap):
        message = tap.get("message") or {}
        chat = message.get("chat", {})
        if not self.is_reviewer(chat):
            return
        key = message["message_id"]
        kind, _, detail = tap["data"].partition(":")
        if kind == "lang":
            result = self.set_language(self.langs.find(detail))
            telegram("answerCallbackQuery", callback_query_id=tap["id"], text=result)
            return telegram("editMessageText", chat_id=chat["id"], message_id=key, text=result)
        if kind == "draft":
            return self.draft_tapped(tap, key, detail)
        if kind == "say":
            telegram("answerCallbackQuery", callback_query_id=tap["id"])
            return self.offer_statements() if detail == "more" else self.draft_card(self.offers[int(detail)])
        if key in self.done:
            telegram("answerCallbackQuery", callback_query_id=tap["id"], text="Already dealt with")
            return
        action, book, ch, v = tap["data"].split(":")
        ref = (BOOKS[int(book)], int(ch), int(v))
        name = title_of((*ref, ref[2]))
        if action == "skip":
            result = f"❌ Skipped {name}"
        elif not self.detector.approve(ref):
            result = f"☑️ {name} was already posted"
        elif send_post(self.langs, (*ref, ref[2]), self.codes):
            result = f"✅ Posted {name}"
            self.project((*ref, ref[2]))
        else:
            self.detector.posted.pop(ref, None)
            telegram("answerCallbackQuery", callback_query_id=tap["id"], text="Couldn't post it. Try again.")
            return
        self.done.add(key)
        print(f"  reviewer: {result}")
        telegram("answerCallbackQuery", callback_query_id=tap["id"], text=result)
        telegram("editMessageText", chat_id=chat["id"], message_id=key, text=result)  # removes the buttons

    def command(self, message):
        text, chat = message.get("text", ""), message["chat"]
        if not text.startswith("/"):
            return
        name, _, rest = text[1:].partition(" ")
        name, rest = name.split("@")[0].lower(), rest.strip()
        reviewer = self.is_reviewer(chat)
        if name == "here" and reviewer and rest and rest != "group":
            return telegram("sendMessage", chat_id=chat["id"], text=self.post_at_link(rest))
        if name == "here":
            return self.post_here(message) if REVIEW else None
        if name in PRIVATE and not reviewer:
            reply = "Only the reviewer can use that."
        elif name in ("start", "help"):
            commands = PUBLIC | PRIVATE if reviewer else PUBLIC
            reply = "I post scriptures while the preacher speaks.\n\n" + "\n".join(
                f"/{c} - {about}" for c, about in commands.items())
            reply += "".join(f"\n\n<i>{html.escape(t.credit)}</i>" for t in self.langs.all.values() if t.credit)
        elif name == "verse":
            ref, codes = self.read(rest)
            if ref:
                reply = make_post(self.langs, ref, codes or self.codes)
                have = {code for code in codes or [] if self.langs.all[code].verses(*ref)}
                if codes and len(have) < len(codes):
                    reply += "\n\n<i>My copy doesn't have this verse in the other language, so here's the English.</i>"
            elif codes and not self.langs.split(rest)[0]:
                reply = "No verse has come up yet. Try /verse John 3:16 twi"
            else:
                reply = "I couldn't find that. Try /verse John 3:16"
        elif name == "language":
            codes = self.langs.find(rest) if rest else None
            if codes:
                reply = self.set_language(codes)
            elif rest:
                reply = "I have " + ", ".join(t.name for t in self.langs.all.values()) + ". You can also say /language both"
            else:
                buttons = [{"text": t.name, "callback_data": f"lang:{code}"} for code, t in self.langs.all.items()]
                buttons = [buttons[k:k + 2] for k in range(0, len(buttons), 2)]
                if len(self.langs.all) > 1:
                    buttons.append([{"text": "Both" if len(self.langs.all) == 2 else "All of them", "callback_data": "lang:both"}])
                return telegram("sendMessage", chat_id=REVIEW, text=f"Now posting in {self.langs.names(self.codes)}. Change it to:",
                                reply_markup={"inline_keyboard": buttons})
        elif name == "main":
            if CHAT:
                target.clear()
                target["chat_id"] = CHAT
                reply = "📍 Now posting in the main channel."
            else:
                reply = "TELEGRAM_CHAT_ID isn't set, so I don't know the main channel."
        elif name == "resume" and not target:
            reply = "Send /here in the comments under the post first, so I know where to post."
        elif name in ("pause", "resume"):
            self.closing = None
            self.paused = name == "pause"
            print(f"  reviewer: {name}d")
            reply = "⏸ Paused. Send /resume to carry on." if self.paused else "▶️ Listening again."
        elif name == "stop":
            # Asks twice, because the bot can't be started again from Telegram.
            if self.closing:
                return self.shut_down()
            if time.monotonic() - self.stop_asked > 30:
                self.stop_asked = time.monotonic()
                reply = ("This shuts me down, and I can only be started again from the computer. "
                         "Send /stop again within 30 seconds to confirm, or use /pause for a break.")
            else:
                self.paused = True
                if not (sent or self.heard):
                    return self.shut_down()
                self.closing = time.monotonic() + 3600
                telegram("sendMessage", chat_id=chat["id"], text=(
                    "I've stopped listening and I'm writing the sermonette, which can take several minutes. Post or skip it and I'll shut down. "
                    "If you don't choose within 5 minutes of getting it, I'll shut down without posting. Send /stop again to skip it, or /resume to carry on."))
                threading.Thread(target=self.finish_up, daemon=True).start()
                return
        elif name == "card":
            return self.draft_card(rest) if rest else self.offer_statements()
        elif name == "sermonette":
            if rest:
                return self.draft_sermonette(rest)
            telegram("sendMessage", chat_id=chat["id"], text="Writing it now. This can take several minutes.")
            threading.Thread(target=self.draft_sermonette, daemon=True).start()
            return
        elif name == "recap":
            if self.draft_recap():
                return
            reply = "No verses posted yet."
        elif name == "post":
            # Only a clear reference, so a loose guess can't go out to everyone.
            text, codes = self.langs.split(rest)
            refs = Detector(self.bible).feed(text) if text else [self.last] if codes and self.last else []
            if not refs:
                reply = "Give me a full reference, like /post John 3:16 or /post John 3:16 twi"
            elif send_post(self.langs, refs[0], codes or self.codes):
                book, ch, start, end = refs[0]
                for v in range(start, end + 1):
                    self.detector.posted[book, ch, v] = self.detector.clock()
                self.project(refs[0], codes)
                reply = f"✅ Posted {title_of(refs[0])}"
            else:
                reply = "Couldn't post it. Try again."
        elif name == "undo":
            if not sent:
                reply = "I haven't posted anything since I started."
            elif telegram("deleteMessage", chat_id=sent[-1][2][0], message_id=sent[-1][2][1]):
                _, label, _, ref = sent.pop()
                if self.screen and ref:
                    self.screen.clear(ref)
                reply = f"🗑 Deleted {html.escape(label)}"
            else:
                reply = "Telegram wouldn't let me delete it. Please delete it in the channel."
        elif name in ("next", "back"):
            reply = (self.screen.move(1 if name == "next" else -1) if self.screen
                     else "The projector screen isn't on. Start me with --screen.")
        elif name == "clear":
            if self.screen:
                self.screen.clear()
            reply = "Screen cleared." if self.screen else "The projector screen isn't on. Start me with --screen."
        elif name == "list":
            reply = "\n".join(f"{at}  {html.escape(label)}" for at, label, _, _ in sent[-60:]) or "Nothing posted yet."
        else:
            return
        telegram("sendMessage", chat_id=chat["id"], text=reply, parse_mode="HTML")

    def inline(self, query):
        text, codes = self.langs.split(query["query"])
        refs = look_up(self.bible, self.meaning, text) if text else []
        codes = codes or ["english"]
        telegram("answerInlineQuery", inline_query_id=query["id"], cache_time=300, results=[
            {"type": "article", "id": str(i), "title": self.langs.blocks(ref, codes)[0][0],
             "description": self.langs.blocks(ref, codes)[0][2][0][1][:120],
             "input_message_content": {"message_text": make_post(self.langs, ref, codes), "parse_mode": "HTML"}}
            for i, ref in enumerate(refs)])

    def prepare(self):
        """Forget taps and commands sent while the bot was off, and fill in the / menu."""
        telegram("deleteWebhook", drop_pending_updates=True)
        menu = lambda commands: [{"command": c, "description": d} for c, d in commands.items()]
        telegram("setMyCommands", commands=menu(PUBLIC))
        if REVIEW:
            telegram("setMyCommands", commands=menu(PUBLIC | PRIVATE), scope={"type": "chat", "chat_id": REVIEW})

    def run(self):
        self.prepare()
        self.watch()

    def watch(self):
        offset = None
        while not self.stopping:
            if self.closing and time.monotonic() > self.closing:
                self.shut_down()
                break
            updates = telegram("getUpdates", wait=40, timeout=25, offset=offset, allowed_updates=UPDATES)
            if updates is None:
                time.sleep(5)
            for u in updates or []:
                offset = u["update_id"] + 1
                try:
                    if "callback_query" in u:
                        self.tapped(u["callback_query"])
                    elif "message" in u:
                        self.notice(u["message"])
                        self.command(u["message"])
                    elif "inline_query" in u:
                        self.inline(u["inline_query"])
                except Exception as e:  # one bad message mustn't stop the rest
                    print(f"  problem handling a Telegram message ({type(e).__name__})")


def split_at_pauses(blocks):
    """Group 0.1s blocks into chunks of speech, cut where the preacher pauses."""
    import numpy as np
    chunk, quiet, noise = [], 0, 0.01
    for block in blocks:
        level = float(np.sqrt(np.mean(block ** 2)))
        # Track the room's background level so it adapts to your hall.
        noise = max(0.0005, level) if level < noise else noise * 1.005
        quiet = quiet + 1 if level < max(0.003, noise * 2.5) else 0
        chunk.append(block)
        if (len(chunk) >= 40 and quiet >= 5) or len(chunk) >= 140:  # 4s + pause, or 14s
            yield np.concatenate(chunk), quiet < len(chunk)
            chunk, quiet = [], 0
    if chunk:
        yield np.concatenate(chunk), quiet < len(chunk)


def level_up(audio):
    """Bring quiet speech up to a normal level, so the speech detector doesn't skip it."""
    import numpy as np
    peak = float(np.percentile(np.abs(audio), 99.5))
    return np.clip(audio * min(20, 0.5 / peak), -1, 1) if 0.002 < peak < 0.5 else audio


def save_audio(blocks, path):
    """Pass sound through while also writing it to a WAV file."""
    with wave.open(path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(RATE)
        for block in blocks:
            f.writeframes((block.clip(-1, 1) * 32767).astype("<i2").tobytes())
            yield block


def microphone(device, stopped):
    import sounddevice as sd
    blocks = queue.Queue()

    def callback(data, frames, when, status):
        if status:
            print("  audio:", status)
        blocks.put(data[:, 0].copy())

    with sd.InputStream(samplerate=RATE, channels=1, blocksize=BLOCK, device=device, callback=callback):
        warned = 0
        while not stopped():
            try:
                block = blocks.get(timeout=1)
            except queue.Empty:
                continue
            yield block
            if blocks.qsize() > 200 and time.time() - warned > 30:
                warned = time.time()
                print("  falling behind by 20s: try WHISPER_MODEL=base.en")


def recording(path):
    import av
    import numpy as np
    resample = av.AudioResampler(format="flt", layout="mono", rate=RATE)
    left = np.zeros(0, dtype="float32")
    with av.open(path) as f:
        if not f.streams.audio:
            sys.exit("That file has no sound in it.")
        if f.duration:
            print(f"{f.duration / 1e6 / 60:.1f} minutes of audio")
        for frame in f.decode(audio=0):
            left = np.concatenate([left, *(x.to_ndarray().reshape(-1) for x in resample.resample(frame))])
            while len(left) >= BLOCK:
                yield left[:BLOCK]
                left = left[BLOCK:]
    if len(left):
        yield left


def show_chats():
    seen = {}
    for u in telegram("getUpdates", allowed_updates=UPDATES) or []:
        for item in u.values():
            if isinstance(item, dict) and "chat" in item:
                seen[item["chat"]["id"]] = item["chat"].get("title") or item["chat"].get("first_name")
    for chat_id, title in seen.items():
        print(chat_id, title)
    if not seen:
        print("Nothing yet. Send the bot a message, or post in the channel, then run this again.")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("chats", "hello", "hello-review", "type", "devices", "dry-run", "exact", "screen", "lan"):
        p.add_argument(f"--{flag}", action="store_true")
    p.add_argument("--file", help="a sermon recording (mp3, m4a, wav, mp4...)")
    p.add_argument("--comments", action="store_true", help="wait for /here, then post in the comments there")
    p.add_argument("--language", default="english", help="english, twi or both")
    p.add_argument("--card", metavar="WORDS", help="save a sample card as card.jpg")
    p.add_argument("--sermonette", metavar="REPORT.csv", help="write a sermonette from a report")
    p.add_argument("--save-audio", metavar="FILE.wav", help="keep a recording of what the microphone heard")
    p.add_argument("--device", type=int, help="input number from --devices")
    a = p.parse_args()

    if a.devices:
        import sounddevice as sd
        return print(sd.query_devices())
    if a.card:
        Path("card.jpg").write_bytes(make_card(a.card, PREACHER, CHURCH))
        return print("Saved card.jpg")
    if a.sermonette:
        text, problem = sermonette.write(sermonette.from_report(a.sermonette), CHURCH, print)
        return print("\n" + (text or problem))
    if a.chats:
        return show_chats()
    if a.file and not Path(a.file).is_file():
        sys.exit(f"Can't find {a.file}")

    live = not (a.type or a.dry_run or a.file)
    if a.comments:
        if live and not (TOKEN and REVIEW):
            sys.exit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_REVIEW_CHAT_ID first.")
        target.clear()
    elif live and not (TOKEN and CHAT):
        sys.exit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID first.")
    bible = Bible()
    langs = Languages(bible)
    codes = langs.find(a.language)
    if not codes:
        sys.exit(f"I don't have '{a.language}'. Choose from: {', '.join(langs.all)}, both")
    if a.hello:
        return print("Sent. Check your channel." if send_post(langs, ("Psalms", 119, 105, 105), codes) else "Not sent.")
    if a.hello_review and not REVIEW:
        sys.exit("Set TELEGRAM_REVIEW_CHAT_ID first.")

    meaning = None
    if not (a.exact or a.hello_review):
        from meaning import Meaning
        print("Getting the verses ready...")
        meaning = Meaning(bible, float(os.getenv("MATCH_LEVEL", "0.68")))
    at = 0.0  # position in a recording, in seconds
    detector = Detector(bible, meaning=meaning, ask_margin=float(os.getenv("ASK_MARGIN", "0.05")),
                        clock=(lambda: at) if a.file else time.time)
    screen = None
    if (a.screen or a.lan) and not (a.file or a.hello_review):
        from screen import Screen
        port = int(os.getenv("SCREEN_PORT", "8000"))
        turn = os.getenv("SCREEN_TURN", "auto").lower()
        screen = Screen(float(os.getenv("SCREEN_SECONDS", "60")), CHURCH,
                        turn if turn in ("auto", "manual") else float(turn),
                        int(os.getenv("SCREEN_LETTERS", "300")))
        screen.serve(port, a.lan)
        webbrowser.open(f"http://localhost:{port}")
    assistant = Assistant(langs, detector, meaning, screen, codes)
    outbox = Outbox()

    if a.hello_review:
        assistant.prepare()
        if not assistant.ask(("Psalms", 136, 1), "This is a test. Tapping Post sends it to your channel."):
            return print("Not sent.")
        print("Sent. Tap a button in Telegram, then press Ctrl+C here.")
        return assistant.watch()
    if live:
        assistant.paused = not target
        threading.Thread(target=assistant.run, daemon=True).start()
        if not target:
            print("Waiting: send /here in the comments under the post, and I'll start listening.")
        if not REVIEW:
            print("No TELEGRAM_REVIEW_CHAT_ID set: near matches will be dropped and /pause, /post, /undo won't work.")

    rows = []

    def handle(text):
        refs = detector.feed(text)
        for ref in refs:
            print(make_post(langs, ref, assistant.codes), "\n")
            assistant.project(ref)
            if live:
                outbox.add(send_post, langs, ref, list(assistant.codes))
            rows.append(("POST", title_of(ref), "", text))
        if refs:
            return
        near, closest = detector.suggestion, detector.closest
        if near:
            name = title_of((*near, near[2]))
            note = "" if live else " [test mode: not sent to Telegram]"
            print(f"  ASK: {name}? score {closest[1]:.2f} (posts by itself at {closest[2]:.2f}){note}")
            if live and REVIEW:
                outbox.add(assistant.ask, near, text)
            rows.append(("ASK", name, f"{closest[1]:.2f}", text))
        elif closest:
            (book, ch, v), score, needed = closest
            if not live:
                why = "already posted" if (book, ch, v) in detector.posted else "too weak"
                print(f"  no post. Closest was {book} {ch}:{v}, score {score:.2f} ({why})")
            rows.append(("", f"{book} {ch}:{v}", f"{score:.2f}", text))
        else:
            if not live:
                print("  no post. Nothing matched.")
            rows.append(("", "", "", text))

    if a.type:
        print("Type what the preacher says. Ctrl+C to stop.")
        while True:
            handle(input("> "))

    from faster_whisper import WhisperModel
    print(f"Loading {MODEL} (the first run downloads it)...")
    model = WhisperModel(MODEL, device="cpu", compute_type="int8")
    report, surely = [], []
    try:
        if not a.file:
            print("Listening. Ctrl+C to stop.")
        source = recording(a.file) if a.file else microphone(a.device, lambda: assistant.stopping)
        if a.save_audio and not a.file:
            print(f"Saving the sound to {a.save_audio}")
            source = save_audio(source, a.save_audio)
        for audio, has_sound in split_at_pauses(source):
            if assistant.stopping:
                break
            stamp = f"{int(at) // 60}:{int(at) % 60:02d}"
            if has_sound and not assistant.paused:
                parts, _ = model.transcribe(level_up(audio), language="en", beam_size=2, vad_filter=True,
                                            condition_on_previous_text=False)
                # Skip parts that are probably not speech (music, clapping), unless Whisper is sure of the words.
                parts = [s for s in parts if s.no_speech_prob < 0.6 or s.avg_logprob > -0.5]
                text = " ".join(s.text.strip() for s in parts)
                sure = min((math.exp(s.avg_logprob) for s in parts), default=0)
                if text and not (assistant.paused or assistant.stopping):
                    print((f"[{stamp}] " if a.file else "") + f"heard ({sure:.0%} sure): {text}")
                    surely.append(sure)
                    assistant.heard.append((text, sure))
                    handle(text)
                    report += [(stamp, *row, f"{sure:.0%}") for row in rows]
                    rows.clear()
            at += len(audio) / RATE
    finally:
        outbox.finish()
        if live:
            save_history()
        if a.file and report:  # saved even if you stop early
            out = Path(a.file).stem + " report.csv"
            with open(out, "w", newline="", encoding="utf-8-sig") as f:
                csv.writer(f).writerows([("Time", "Action", "Verse", "Score", "Heard", "Sure of words"), *report])
            posts, asks = (sum(r[1] == k for r in report) for k in ("POST", "ASK"))
            print(f"\n{posts} posted, {asks} to approve. Saved to {out}")
        if surely:
            print(f"Whisper was {sum(surely) / len(surely):.0%} sure of the words on average, over {len(surely)} lines.")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
