# Audio Sync for BBS FS

Automatic voice-line coloring for the BBS FS audio editor. Open a recording, click **A**, tell it how
many characters speak, and each character's lines get their own color. It runs entirely on your own
computer: no account, no login, and your audio is never uploaded.

**Supports:** Minecraft 1.20.4, Fabric Loader 0.16.14+, Java 17+, BBS FS 2.5.2 (below 2.6) and 2.7 (below 2.8).

## What to expect (honest numbers)

Tested on one real one-minute recording with 3 characters, checked against hand-made colors:
about **98.5% of the speaking time received the right character's color**, and the automatic
character count guessed correctly. That is one recording, so treat it as encouraging, not a
guarantee. Similar voices, very short lines, noise, and people talking over each other are the
hard cases. When you know how many characters there are, **type the number**: it is the biggest
accuracy boost. The result is a proposal. Skim it, fix a section or two with **R** or **P**, then save.

Speed on a single CPU core: about 50-75 seconds for a 16-minute recording, so a 30-minute file
should take a couple of minutes. The voice engine runs on the CPU. It does not use the graphics card.

## Install

1. Put the jar in your Minecraft `mods` folder next to BBS FS.
2. Start Minecraft once. Audio Sync creates `config/audio-sync/backend/`.
3. Install **64-bit Python 3.11** (3.10 and 3.12 also work) from python.org. On Windows, tick
   *"Add python.exe to PATH"* and keep the *py launcher* option.
4. Run `config/audio-sync/backend/Setup-Windows.cmd` (macOS/Linux: `setup-unix.sh`). It needs a
   connection once, takes about a minute, and downloads roughly 120 MB (about 340 MB on disk: small
   Python packages plus two voice models). It has no PyTorch, no account and no Hugging Face login.

You only do steps 3 and 4 once. Models are checked against fixed fingerprints after downloading.

## Use

Open an audio file in the BBS audio editor (a WAV or OGG file in your BBS assets folder, up to 90 minutes).

| Button | What it does |
| --- | --- |
| **A** | Asks how many characters speak (1-32; **0** = estimate), then colors the voice lines. |
| **X** | Cancels a running analysis. |
| **U** | Undoes the last Audio Sync change. |
| **P** | Recolors one character everywhere in this file: `2 \| #FF8800`. |
| **R** | Gives the selected section to another character: select a section, click R, type its number. |

Use BBS **Save** to keep the result. Character 1 is whoever speaks the most. After a run you get a
list of the **least sure sections** (about the weakest 12%, at most 40, 10 shown) to check first. These
only point at the most doubtful parts; other sections can still be wrong.

Sections are never painted across silence, so pauses stay visible, like when you color line by line.
Changing colors while analysis is running discards the result instead of overwriting your edits.

## Upgrading from 0.3.x

Install the new jar, start Minecraft, then run the setup script again (it keeps the old `.venv`). The
old teaching feature and `speakers.json` profiles are gone because characters change every video.
Your old `config.json` is kept as a backup. Old PyTorch files stay in `.venv`; delete
`config/audio-sync/backend/.venv` before running setup to reclaim the space.

## Settings

`config/audio-sync/config.json`:

| Setting | Meaning |
| --- | --- |
| `python` | Use a specific Python instead of the one setup installed (leave empty normally). |
| `maxSpeakers` | Highest character count the automatic estimate may choose (2-32, default 10). |
| `timeoutMinutes` | Stop an analysis that runs longer than this (default 30). |

Progress and errors are written to `config/audio-sync/analysis.log`.

## How it works

1. **Silero VAD** finds speech and keeps the original timestamps.
2. **NVIDIA TitaNet-small** (through sherpa-onnx) makes a voice fingerprint for short overlapping windows.
3. **Ward clustering** groups the fingerprints into the number of characters you gave (or an estimate).
4. **Time smoothing** (Viterbi) removes flicker, and speaker changes inside a continuous stretch are found.

## Known limits

- If one voice actor plays several characters, voices cannot tell them apart.
- Overlapping speech is assigned to one speaker.
- Speaker switches without a pause can be placed 0.2-0.5 s early or late.
- The automatic count is a best guess, especially for long files with many characters.
- The engine runs on the CPU only; there is no graphics-card path yet.

## Build and test

```
gradle build
python src/main/resources/backend/setup_backend.py
src/main/resources/backend/.venv/bin/python -m unittest discover -s tests -v
src/main/resources/backend/.venv/bin/python tests/smoke_inference.py
```

On Windows use `.venv\Scripts\python.exe`. The smoke test needs `espeak-ng`.

## Licenses and credits

Audio Sync is MIT licensed. The setup script downloads, and does not redistribute:
Silero VAD (MIT), NVIDIA NeMo TitaNet-small via sherpa-onnx (check NVIDIA's model terms before
redistributing it), and sherpa-onnx (Apache-2.0).
