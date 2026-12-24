# Guyanonymous' Inpaint Marker

Your AI made some pictures and a few spots are wrong. Mark them, type what to fix, press **Send back**, and the same
AI session gets everything: the file names, the generation settings, the pictures, black-and-white masks and your
notes. No uploading, copying or pasting.

![The marking page with two numbered spots and a note for each](docs/marking-page.jpg)

It is made for **Claude Code**, including the **Code tab of the Claude desktop app**. Other AI tools that can run
commands on your computer can use it too, and it also works with no AI at all.

**Contents:** [Requirements](#requirements) · [Install](#install) · [Using it](#using-it) · [What comes back](#what-comes-back) · [Repainting](#repainting) · [Other AI tools](#other-ai-tools) · [Privacy and safety](#privacy-and-safety) · [Troubleshooting](#troubleshooting) · [What has been tested](#what-has-been-tested) · [License](#license)

## Requirements

- **Python 3.** Nothing else to install.
- A web browser (the Claude desktop app has one built in).
- For the AI part: Claude Code, in a terminal or in the desktop app's **Code** tab. The ordinary chat tab cannot run
  it, because it needs to run a program on your computer.
- Optional, only for repainting: Forge Neo, Forge or AUTOMATIC1111 started with `--api`.

## Install

Pick one.

### A. Copy the skill folder (simplest)

1. Download `inpaint-marker-skill-v1.2.zip` from [Releases](https://github.com/Guyanonymous-x/guyanonymous_inpaint_marker/releases).
2. Unzip it into your skills folder, so that `SKILL.md` ends up here:
   - Windows: `%USERPROFILE%\.claude\skills\inpaint-marker\SKILL.md`
   - macOS and Linux: `~/.claude/skills/inpaint-marker/SKILL.md`
3. Start a new session.

### B. Install as a plugin

In a terminal with the Claude Code command line:

```
claude plugin marketplace add Guyanonymous-x/guyanonymous_inpaint_marker
claude plugin install inpaint-marker@guyanonymous
```

The plugin is then also there in the desktop app's local sessions. As a plugin its command is
`/inpaint-marker:inpaint-marker`.

### Make the two trigger words firm (optional)

The skill already says to open when a line of your message is only `fix` or `inpaint`. To make that a standing rule,
add this line to your `CLAUDE.md` file (`~/.claude/CLAUDE.md` for every project):

```
When a line I type is only the word fix or inpaint, use the inpaint-marker skill at once.
```

## Using it

In a session, type `fix` or `inpaint` on a line of its own, or say "open the marker on the pictures in <folder>". A
page opens (beside the chat in the desktop app).

1. **Mark each spot.** **Box** or **Outline**: each one is a new spot. **Brush**: strokes add to the chosen spot;
   **New spot** starts another.
2. **Type what to fix** under each spot. **About the whole picture** is for anything that is not one spot.
3. **Choose what happens** when it arrives: repaint the spots now, tell me the plan first, or only take my notes.
4. **Send back.** The session wakes up with your marks.

Also: **Undo** (Ctrl+Z), **Delete**, **Clear picture**, zoom with − **Fit** +, the arrow keys or the small pictures to
move between pictures, and **Refresh** for pictures made since the page opened. Half-done marks are saved as you go.

## What comes back

One folder per send, in `InpaintMarker` in your home folder:

| File | What it is |
|---|---|
| `NOTES.md`, `notes.json` | your notes, the position of each spot, the file paths and the full generation settings |
| `picture.png` | an exact copy of the picture under its own file name |
| `picture.txt` | its settings file, if it had one |
| `picture.marked.png` | the picture with the numbered spots drawn on it |
| `picture.mask.png` | all spots, white = repaint |
| `picture.mask1.png`, `mask2`, ... | one mask per spot |

The masks can be used by hand in any inpainting tool. Settings are read from PNG files made by AUTOMATIC1111, Forge
and similar tools, or from a `.txt` file of the same name. JPG and WebP pictures can be marked too.

## Repainting

If you choose **Repaint the spots now**, the session sends each marked picture to your local generator
(`http://127.0.0.1:7860` by default) with its own prompt and settings, a new seed, denoising 0.6 and the mask. One
picture at a time, never retried. Results are saved as `picture.fixed.png` next to the copy. It stops and says why if
the generator is busy or has a different model loaded.

By hand:

```
python marker.py repaint "path/to/the/package/folder" --dry-run
```

Drop `--dry-run` to render.

## Other AI tools

Any assistant that can run commands on your computer (Codex CLI, Gemini CLI and the like) can follow
[AGENTS.md](AGENTS.md). With no AI at all:

```
python skills/inpaint-marker/scripts/marker.py open --session "my marks" "path/to/pictures"
```

Open the address it prints, mark, and press Send back.

## Privacy and safety

- The page is served only to your own computer (`127.0.0.1`). The app itself contacts nothing on the internet.
- Your original pictures are only read, never changed.
- Other web pages cannot send or write through it.
- Sent marks include copies of the pictures. They stay in `InpaintMarker` until you delete them.
- If your AI opens one of the pictures, that picture goes to the AI's provider, like any file it reads.

To save somewhere else, add `--returns "folder"` or set `INPAINT_MARKER_RETURNS`.

## Troubleshooting

- **No pictures on the page:** check the folder, add `--deep` if they are in subfolders, then press **Refresh**.
- **The session did not wake:** the script stops if the app is closed. Ask the session to open the marker again; your
  marks are still there.
- **"Forge is busy" or another model is loaded:** wait, or load the model the picture was made with.
- **`python` not found:** use `python3`.

## What has been tested

Tested on Windows 11 with the Claude desktop app (Code tab) and made-up test pictures: marking, sending, waking the
session, and the files that come back. The repaint request has been checked only against a stand-in for Forge.

Not tested yet: a real repaint, macOS, Linux and other AI tools. Please open an issue if something does not work.

Self-test:

```
python -m unittest discover -s tests
```

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md). The pictures and marks you make with it are yours, including for
commercial use.
