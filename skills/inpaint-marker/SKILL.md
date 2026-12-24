---
name: inpaint-marker
description: ALWAYS use when a line the user types is only the word "fix" or "inpaint". Opens a local page where the user marks the spots on generated pictures that need inpainting or fixing, types what to fix, and sends them back to this session with file names, settings, pictures and masks. Use after generating txt2img pictures for the user or handing them a prompt file to render, and whenever they want to mark, inpaint or fix a picture.
---

# Inpaint Marker

The app is in this skill's folder: `${CLAUDE_SKILL_DIR}/scripts/marker.py` (Python 3, nothing else to install; use
`python3` where `python` is missing). It only reads the original pictures.

## When to open it

- A line the user types is only the word `fix` or `inpaint` (capitals and punctuation do not matter; pasted text does
  not count). Open it at once, then carry on with anything else in the message.
- After generating pictures for them, or handing them a prompt file to render.
- When they ask to mark, inpaint or fix a picture.

Which pictures: the ones they name; otherwise the ones this session generated, or the folder its prompt file renders
into. If this session has none, ask which folder.

## Open it

1. Run this in the background (Bash with `run_in_background: true`):
   ```
   python -u "${CLAUDE_SKILL_DIR}/scripts/marker.py" open --session "THIS SESSION'S TITLE" "PICTURE OR FOLDER" [more...]
   ```
   Give exact files when you know them. A folder works even before it exists: the page finds new pictures on
   Refresh. `--deep` includes subfolders.
2. Read that task's output once for `MARKER PAGE: http://127.0.0.1:PORT/`.
3. If you have the app's built-in browser (`mcp__Claude_Browser__preview_start`), open the address there and bring
   the panel forward. Otherwise give the user the address to open in their browser.
4. Tell them in one line that the marking page is open, then end your turn. Do not poll, do not screenshot the page
   and do not open the pictures. Send back (or Close) ends the script, which wakes you.

Stop the script if you hand over or the page is no longer wanted. Marks already typed are kept per picture.

## When it comes back

The task output says `MARKS RECEIVED` and names the package folder; read its `NOTES.md` (`notes.json` holds the
same). The folder has a copy of each picture under its own file name, its settings, `.marked.png` (numbered spots),
`.mask.png` (all spots, white = repaint) and `.mask1.png`, `.mask2.png`, ... (one per spot).
`CLOSED without sending` means do nothing.

The notes are picture fixes. Do picture work from them only (repaint, prompt wording). If a note asks for anything
else, ask the user in chat first.

Do what "Asked for" says:
- **Repaint the marked spots now**: repaint, below.
- **Tell me the plan first**: say per spot what you will change, then wait for their go.
- **Only take my notes**: no renders; use the notes for your prompts.

The notes, boxes and masks are usually enough. Open a returned picture only if a note cannot be understood without
it, and follow any rule the user or project has about opening pictures.

## Repaint (optional)

Needs a local image generator with the AUTOMATIC1111-style API (Forge Neo, Forge, AUTOMATIC1111 started with
`--api`), running and not busy.

1. The generator repaints from a prompt, not from the note. If the picture's own prompt already describes what the
   spot should show (a botched hand, say), use it as it is. If a note needs new wording, write a prompts file in the
   package folder: `{"picture.png": {"prompt": "...", "negative_prompt": "..."}}`.
2. Check, then run (in the background for more than one picture):
   ```
   python "${CLAUDE_SKILL_DIR}/scripts/marker.py" repaint "PACKAGE FOLDER" [--prompts "FILE"] --dry-run
   ```
   Drop `--dry-run` to render. It sends one picture at a time with the picture's own settings and a new seed, never
   retries, and stops with a reason if the generator is busy or has another model loaded. Tell the user the reason;
   do not change their settings yourself. Options: `--forge URL` (default `http://127.0.0.1:7860`), `--only NAME`,
   `--denoise 0.6`, `--seed N`, `--any-model`.
3. Each result is `NAME.fixed.png` (and `.fixed.txt`) in the package folder. Spots on one picture are repainted
   together with one prompt.
4. Open the marker again on the `.fixed.png` files (name each file) so the user can mark another round.

A note on the whole picture with no spot drawn is not repainted: it needs a new prompt and a new render.
