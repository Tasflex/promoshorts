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

Open **Settings** in the studio, paste a key and press Save. That's all. Every key is optional and you only need one
of each kind. Keys are saved on your computer in `data/settings.json` (readable only by you) and are only sent to the
provider they belong to. You can also put them in `.env` instead (see `.env.example`); Settings wins if both are set.

**Script writer** (writes the script from the site's own copy; without one you get a rough draft built from the
site's headings): Anthropic Claude, OpenAI, Google Gemini, Mistral, Groq, DeepSeek, OpenRouter (hundreds of models
with one key), or Ollama for free local models.

**You choose the model.** Once a key is saved, the model box lists the models your key can use, straight from the
provider, so new models show up and retired ones disappear without updating the studio. Pick any of them or type
a name. Leave it blank and the studio takes the newest full-size chat model from that list (Claude defaults to
`claude-opus-5-5`, OpenRouter to `openrouter/auto`). Bigger models write noticeably better scripts.

**Voice** (narration; without one your computer's built-in voice is used: macOS `say`, or `espeak-ng` on Linux):
ElevenLabs (pick the voice per project in the editor), OpenAI, Google Cloud Text-to-Speech, Azure Speech or Deepgram.
Voices and voice models are listed live from the provider in the same way. One OpenAI key covers both the script
and the voice.

"Use" at the top of each section picks a provider explicitly; otherwise the first one with a key is used. Narration
is cached per line, so a re-render only pays for the lines you changed.

<details><summary>The same settings as <code>.env</code> names</summary>

| Setting | Names |
|---|---|
| Script writer to use | `LLM_PROVIDER` = `auto`, `none`, `anthropic`, `openai`, `gemini`, `mistral`, `groq`, `deepseek`, `openrouter`, `ollama` |
| Keys | `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` |
| Models | `ANTHROPIC_MODEL`, `OPENAI_MODEL`, `GEMINI_MODEL`, ... (`<PROVIDER>_MODEL`), or `LLM_MODEL` for any |
| Compatible server | `LLM_BASE_URL` (LM Studio, vLLM, ...: any OpenAI-style server) |
| Voice to use | `TTS_PROVIDER` = `auto`, `local`, `elevenlabs`, `openai`, `google`, `azure`, `deepgram`; `TTS_LANGUAGE` (default `en-US`) |
| Voice keys | `ELEVENLABS_API_KEY`, `GOOGLE_TTS_API_KEY`, `AZURE_SPEECH_KEY` + `AZURE_SPEECH_REGION`, `DEEPGRAM_API_KEY` (OpenAI uses `OPENAI_API_KEY`) |
| Voices and models | `ELEVEN_MODEL`, `OPENAI_VOICE`, `OPENAI_TTS_MODEL`, `OPENAI_TTS_INSTRUCTIONS`, `GOOGLE_VOICE`, `AZURE_VOICE`, `DEEPGRAM_VOICE` |

</details>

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
