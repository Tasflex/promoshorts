# PromoShorts studio

**Open-source AI promo video maker.** Paste a website and get a branded vertical promo video (1080×1920 MP4)
plus a problem-first cover image, ready for TikTok, Instagram Reels and YouTube Shorts.

It runs on your own computer with your own API keys. There are no accounts, no credits and no limits.

![PromoShorts](studio/static/og.png)

- **Problem-first scripts.** Every video opens on the viewer's problem, then shows the business as the fix.
- **On brand automatically.** Copy, colours and logo come straight from the website.
- **Fully editable.** Change every scene's narration, captions, content, colours, look and cover, with previews.
- **MIT licensed.** Use it for your own business or your clients'.

Prefer not to install anything? There is a [hosted version](https://promoshortsz.com) with a few free videos.

## Quick start

Needs Python 3.9+ and macOS or Linux (on Windows, use WSL).

```bash
git clone https://github.com/Tasflex/promoshorts.git && cd promoshorts
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env        # add your keys (all optional, see below)
.venv/bin/uvicorn studio.main:app --port 8000
```

Open http://localhost:8000 and paste a website.

## Your keys

All keys are optional, and you only need one of each kind. The studio uses the first one it finds (in the order
below), or the one you choose with `LLM_PROVIDER` / `TTS_PROVIDER`. The dashboard shows which ones are active.

**Script writer** (writes the script from the site's own copy; without one you get a rough draft built from the
site's headings):

| Provider | Key | Default model |
|---|---|---|
| Anthropic Claude | `ANTHROPIC_API_KEY` | `claude-opus-5-5` |
| OpenAI | `OPENAI_API_KEY` | `gpt-4.1` |
| Google Gemini | `GEMINI_API_KEY` | `gemini-2.5-flash` |
| Mistral | `MISTRAL_API_KEY` | `mistral-large-latest` |
| Groq | `GROQ_API_KEY` | `llama-3.3-70b-versatile` |
| DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-chat` |
| OpenRouter (hundreds of models) | `OPENROUTER_API_KEY` | `openrouter/auto` |
| Ollama (local, free, no key) | set `LLM_PROVIDER=ollama` | `llama3.1` |

Set `LLM_MODEL` to use another model from your provider. `LLM_BASE_URL` points any of the OpenAI-style providers
at a compatible server (for example LM Studio or vLLM). Big models write noticeably better scripts than small ones.

**Voice** (narration; without one your computer's built-in voice is used: macOS `say`, or `espeak-ng` on Linux):

| Provider | Key | Voice setting (default) |
|---|---|---|
| ElevenLabs | `ELEVENLABS_API_KEY` | pick from 10 voices in the editor |
| OpenAI | `OPENAI_API_KEY` | `OPENAI_VOICE` (`alloy`) |
| Google Cloud Text-to-Speech | `GOOGLE_TTS_API_KEY` | `GOOGLE_VOICE` (`en-US-Neural2-D`) |
| Azure Speech | `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION` | `AZURE_VOICE` (`en-US-AndrewNeural`) |
| Deepgram | `DEEPGRAM_API_KEY` | `DEEPGRAM_VOICE` (`aura-2-thalia-en`) |

One OpenAI key covers both the script and the voice. To mix, say Gemini for scripts and the free local voice, set
`GEMINI_API_KEY` and `TTS_PROVIDER=local`.

Keys stay in your `.env` and are only sent to the provider they belong to. Narration is cached per line, so a
re-render only pays for the lines you changed.

**Optional: website screenshots.** `.venv/bin/pip install playwright` then `.venv/bin/python -m playwright install
chromium` (on Linux also `install-deps chromium`). New projects then get a phone-size screenshot of the homepage
for the `site_tour` scene, and sites built with JavaScript are read as the browser shows them.

## How it works

1. **Read** (`pipeline/scrape.py`, `pipeline/site.py`): the homepage plus pricing, features and about pages: copy,
   buttons, brand colours and logo. Internal and private network addresses are blocked, redirects included.
2. **Plan** (`pipeline/planner.py`, `pipeline/llm.py`): the AI writes the script as structured JSON that fills fixed scene templates,
   using only facts from the site.
3. **Edit** (`studio/`): a storyboard editor with still previews of every scene and the cover.
4. **Render** (`engine/`, voices in `engine/tts.py`): Skia animation, narration, word-highlighted captions and ffmpeg encoding.

Looks: `clean`, `bold`, `dark`, `editorial`, `playful` (`engine/looks.py`). Each keeps the brand's colours but
changes the type, background, cards, captions, transitions and cover. Fonts are bundled in `engine/fonts`
(SIL Open Font License).

Scene templates (`engine/templates.py`): `site_tour`, `problem_hook`, `brand_intro`, `pick_list`, `score_card`,
`steps`, `checklist`, `quote`, `big_stat`, `cta`, `before_after`, `how_it_works`, `myth_fact` and `compare`.

## Good to know

- Projects, previews and videos are kept in `data/` (change it with `DATA_DIR`). Back it up if you care about it.
- The studio has no login, so it only answers on `localhost`. To open it from another device on a network you
  trust, add that host name to `ALLOWED_HOSTS` and start uvicorn with `--host 0.0.0.0`. Don't put it on the
  public internet as it is.
- Run the tests with `.venv/bin/python -m unittest discover tests`.

## Contributing

Bug reports, ideas and pull requests are welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

MIT, see [LICENSE](LICENSE). Bundled fonts are under the SIL Open Font License (`engine/fonts/OFL-*.txt`).
