# Sermon Scripture Bot

A Telegram bot that listens to a preacher and posts the matching scripture (KJV) while he speaks.

It catches verses he:

- **names**: "John 3:16", "First Corinthians 13 verses 4 to 7", or "verse 17" once he's in a chapter
- **quotes**: "The Lord is my shepherd, I shall not want"
- **says in his own words**: "Children, listen to your parents" brings up Ephesians 6:1

Clear matches post straight away. Less certain ones go to a reviewer with **Post** and **Skip** buttons.

Speech recognition and verse matching run on your computer, so there are no AI fees or API keys.

**[▶ Watch the bot in action](bot-output.mp4)**

## Setup

You need [uv](https://docs.astral.sh/uv/), a microphone or mixer feed, and a Telegram account. The commands below are for Windows PowerShell.

**1. Install**

```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
```

On Linux, also run `sudo apt install libportaudio2`.

**2. Create the bot**

Message [@BotFather](https://t.me/BotFather) on Telegram, send `/newbot` and copy the token. Add the bot to your channel as an admin that can post messages.

**3. Add your settings**

```powershell
$env:TELEGRAM_BOT_TOKEN="your-token"
$env:TELEGRAM_CHAT_ID="@yourchannel"
$env:TELEGRAM_REVIEW_CHAT_ID="your-telegram-id"
```

To find the IDs, send the bot a private message, post something in the channel, then run `uv run python bot.py --chats`. A private channel's ID starts with `-100`. The review ID is a Telegram ID, not a phone number.

These last until you close the terminal. **Never commit your token.** If it leaks, get a new one from @BotFather.

**4. Check it works**

```powershell
uv run python bot.py --hello          # posts a test verse to the channel
uv run python bot.py --hello-review   # sends the reviewer a test with buttons
```

## Going live

```powershell
uv run python bot.py --devices        # find your input number
uv run python bot.py --device 1
```

It's live when you see `Listening`. Press Ctrl+C or send `/stop` twice in Telegram to stop. The first run downloads the speech model (about 500 MB), so do that before the service.

- Start it when the preaching begins, because worship songs can set off posts.
- Use a mixer feed if you can. Clean sound makes the biggest difference.
- Keep the computer plugged in, awake and online.

## Projector screen

Add `--screen` to show each verse full screen in the hall as well:

```powershell
$env:CHURCH_NAME="Your Church"
uv run python bot.py --device 1 --screen
```

A page opens at `http://localhost:8000`. Set Windows to **Extend** the display (Win+P), drag the page to the projector and press F11.

- Verses that need approval only appear after someone taps **Post**.
- Long passages are split into pages that turn by themselves. To turn them yourself, click the page once, then use the arrow keys, Space or a presentation clicker, or send `/next` and `/back` in Telegram. After that, the page stays until you move it, clear it, or a new verse comes.
- **Highlight:** click a word, or drag across several. Do it again to remove it.
- **Draw:** press P for the pen, and P again to go back to the highlighter. E erases all marks on the page.
- A marked verse stays up until you turn the page, clear it, or a new verse comes.
- Press C to clear the screen.
- `/clear` in Telegram blanks the screen. `/undo` removes the verse from both places.
- It keeps working if the internet drops, as long as the speech model is already downloaded.
- To rehearse without posting to Telegram, use `--dry-run --screen`.

**From another computer:** start with `--lan` and open the address it prints. Both computers must be on the same network, and Windows may ask you to allow Python through the firewall. Anyone on that network can open the page, but it only shows verses. The keys only work on the computer running the bot, so use Telegram to turn pages from elsewhere.

**In OBS:** add a Browser source with `http://localhost:8000/?overlay` for a see-through background.

## Using it in Telegram

These work while the bot is running. Send commands in a private chat with the bot, or in a group it's in.

| Command | Who | What it does |
|---|---|---|
| `/verse John 3:16` | Anyone | Looks up a verse. Also takes a chapter or an idea, like `/verse do not worry`. Add a language at the end, like `/verse John 3:16 twi`. `/verse twi` gives the last verse that came up. |
| `/help` | Anyone | Lists the commands |
| `/pause`, `/resume` | Reviewer | Stops and restarts listening |
| `/post John 3:16` | Reviewer | Posts a verse to the channel now. Add `twi` or `both` for another language. `/post twi` reposts the last verse in Twi. |
| `/here` | Reviewer | Sent in the comments under a channel post: posts go into those comments from now on |
| `/main` | Reviewer | Goes back to posting in the main channel |
| `/language` | Reviewer | Switches the channel and projector between English, Twi and both |
| `/stop` | Reviewer | Shuts the bot down. Send it twice to confirm. If verses were posted, it offers a sermonette first, or the list of scriptures if it can't write one. Send it a third time to skip that. It can only be started again from the computer. |
| `/undo` | Reviewer | Deletes the last thing the bot posted |
| `/next`, `/back` | Reviewer | Turns the page on the projector |
| `/clear` | Reviewer | Blanks the projector screen |
| `/card` | Reviewer | Offers a few things the preacher said. Tap a number to turn one into a card. |
| `/card Your words` | Reviewer | Makes a card from exactly those words. `/card John 3:16` makes one from a verse. |
| `/sermonette` | Reviewer | Writes a short sermonette from what it heard, with the scriptures at the end |
| `/sermonette Your text` | Reviewer | Uses your own or corrected text instead. The first line is the title. |
| `/recap` | Reviewer | Lists today's scriptures, ready to post |
| `/list` | Reviewer | Everything posted since the bot started |

Reviewer commands only work in the chat set as `TELEGRAM_REVIEW_CHAT_ID`.

Nothing from `/card`, `/sermonette` or `/recap` goes to the channel until the reviewer taps **Post**. Check the words on a card against what he really said, because speech recognition makes mistakes.

### Sermonettes

Written by [Ollama](https://ollama.com) on your own computer, so it's free and the sermon stays private. Install it, run `ollama pull llama3.2:3b` once, and keep the Ollama app open.

- It leaves out lines Whisper wasn't sure of, takes notes on the sermon in parts, then writes from the notes.
- Small models make mistakes. Read it against what was really preached before you post it.
- It uses a lot of the computer's power, so ask for it after the sermon, not during.

To try it on a recording: run `--file`, then `--sermonette "sermon report.csv"`.

### Posting in a post's comments

1. Add the bot to the channel's **discussion group** (channel info, then **Discussion**) and make it an admin there.
2. Start the bot with `--comments`. It won't listen or post until you tell it where.
3. Open the comments under the post and send `/here@YourBot` from your own account, not as the channel or an anonymous admin.

If you send `/here` in the group itself, it picks the channel post people commented on most recently. The confirmation names the post, so check it's the right one. `/here group` posts in the group's main chat instead.

**If the bot doesn't react to `/here` in the group,** right-click any comment under the post, choose **Copy Message Link**, and send `/here` followed by that link in your private chat with the bot.

The bot deletes the `/here` message if it's allowed to, and confirms in the review chat. Send `/here` again each time there's a new post, or after restarting the bot.

**Inline mode:** in any chat, type `@yourbot John 3:16` and pick a verse to send. Turn it on once: message @BotFather, send `/setinline`, choose your bot, and send a hint such as `John 3:16`.

## Languages

Posts are in English (KJV) unless you start with `--language twi` or `--language both`, or send `/language`. The bot still listens in English only.

Asante Twi is the [Biblica® Open Asante Twi Contemporary Bible™](https://ebible.org/details.php?id=twiasante) (Nkwa Asɛm), © 1996, 2020 Biblica, Inc., under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Keep this credit if you share the project. This copy came from the [BibleNLP eBible corpus](https://github.com/BibleNLP/ebible) and lacks 136 verses, such as Joel 2:28-32 and Malachi 4. The bot shows those in English.

To fill the gaps, download `twiasante_usfm.zip` from the page above and run:

```powershell
uv run python add_bible.py twiasante_usfm.zip twi --name "Asante Twi" --version "Nkwa Asɛm" --credit "Biblica® Open Asante Twi Contemporary Bible™, © 1996, 2020 Biblica, Inc. CC BY-SA 4.0. Original work at www.biblica.com and open.bible."
```

The same command adds other languages from eBible.org. Check that the licence allows sharing first.

## Terminal commands

| Command | What it does |
|---|---|
| `--type` | Type sentences and see what matches. Doesn't post. |
| `--dry-run` | Listen without posting |
| `--file sermon.mp3` | Check a recording and save a CSV report. Doesn't post. |
| `--sermonette "report.csv"` | Write a sermonette from a `--file` report. Doesn't post. |
| `--card "Some words"` | Save a sample card as `card.jpg` |
| `--save-audio sermon.wav` | Keep what the microphone heard, to listen back or rerun with `--file`. Get the preacher's OK first. |
| `--comments` | Wait for `/here`, then post in the comments there |
| `--language both` | Start in `english`, `twi` or `both` |
| `--device 1` | Choose the audio input |
| `--devices` | List audio inputs |
| `--chats` | List chat IDs the bot can see |
| `--hello` | Post a test verse to the channel |
| `--hello-review` | Send the reviewer a test. Tapping **Post** sends it to the channel. |
| `--screen` | Show verses on a projector |
| `--lan` | Same, but other computers on the network can open it |
| `--exact` | Only named verses and quotes, no matching by meaning |

## Settings

| Variable | Default | What it does |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | | Token from @BotFather |
| `TELEGRAM_CHAT_ID` | | Channel or group to post in |
| `TELEGRAM_REVIEW_CHAT_ID` | | Person or group that approves near matches. If it isn't set, near matches are dropped. |
| `WHISPER_MODEL` | `small.en` | `base.en` is faster, `medium.en` is more accurate |
| `CHURCH_NAME` | `THE COMPANY` | Shown on cards, the recap and the projector screen |
| `PREACHER_NAME` | | Shown on cards, if set |
| `SCREEN_SECONDS` | `60` | How long a verse stays on screen |
| `SCREEN_TURN` | `auto` | How pages turn: `auto` (reading speed), `manual`, or a number of seconds |
| `SCREEN_LETTERS` | `300` | About how much text goes on a page. Lower means bigger words and more pages. |
| `SCREEN_PORT` | `8000` | Change it if the port is in use |
| `SERMONETTE_MODEL` | `llama3.2:3b` | Any chat model you have in Ollama |
| `MATCH_LEVEL` | `0.68` | Score needed to post a verse matched by meaning. Raise it for fewer wrong posts. |
| `ASK_MARGIN` | `0.05` | How far below that score it still asks the reviewer |

Verses that aren't in `common_verses.txt` need 0.07 more to post. The bot never asks about near matches to those, because they were nearly always wrong. While the preacher reads through a passage, the next few verses need much less evidence, and "next verse" moves to the next one. A verse won't repeat within 15 minutes.

### Teach it your preacher's phrases

Add lines to `common_verses.txt`, then restart the bot:

```
Galatians 6:7 | What you plant is what you will harvest
```

## How it works

```
audio -> split at pauses -> Whisper -> find the verse -> post, or ask the reviewer
```

| File | Purpose |
|---|---|
| `bot.py` | Audio, speech to text, Telegram, commands |
| `scripture.py` | Finds references and quotes, and stops repeats |
| `meaning.py` | Matches by meaning, using all-MiniLM-L6-v2 |
| `screen.py`, `screen.html` | The projector page |
| `sermonette.py` | Writes the sermonette |
| `cards.py`, `cards/` | Key statements, the card design, logo and fonts |
| `history.csv` | Every verse posted live, saved when the bot stops |
| `common_verses.txt` | Well-known verses in everyday English |
| `languages.py` | Handles the translations |
| `add_bible.py` | Adds a translation from eBible.org |
| `bibles/` | The Bible texts: `kjv.json` and `twi.json` |
| `model/` | The meaning model and a stored vector for each verse. Keep these files together. |
| `test_scripture.py` | Tests: `uv run python test_scripture.py` |

Audio stays on your computer, and so does the transcript. Posted verses go through Telegram, and so does the sentence he said when a verse needs approval.

## Limits

- English only.
- It misses some verses and can post a wrong one, so try `--dry-run` on a real sermon first.
- Posting needs internet.

## Troubleshooting

| Problem | Fix |
|---|---|
| `chat not found` | The ID is wrong, or the reviewer hasn't pressed **Start** in the bot's chat |
| `the bot can't send messages to the bot` | `TELEGRAM_CHAT_ID` is set to the bot. Use the channel. |
| `--chats` shows nothing | Stop any other copy of the bot, send it a new message, and run it again |
| Stuck on `Loading small.en` | The first run is downloading the speech model |
| No `heard:` lines | Wrong input. Check `--devices`. |
| Garbled `heard:` lines | Run with `--save-audio` and listen back. If you can't follow the words, neither can Whisper: get closer or use a mixer feed. On Windows, turn off **Audio enhancements** for the microphone. |
| `falling behind` | Set `WHISPER_MODEL` to `base.en` |
