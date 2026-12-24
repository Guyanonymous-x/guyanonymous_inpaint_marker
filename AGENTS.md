# Instructions for AI assistants

For an assistant that can run commands on the user's computer.

**When to use it:** the user types `fix` or `inpaint` alone on a line, or asks to mark, inpaint or fix pictures.

**Open it** (Python 3, nothing to install; the path is relative to this repository):

```
python -u skills/inpaint-marker/scripts/marker.py open --session "name of this session" "picture or folder"
```

1. It prints `MARKER PAGE: http://127.0.0.1:PORT/`. Give the user that address.
2. The command keeps running until they press **Send back** or **Close**. If your tool limits how long a command may
   run, start it in the background and ask the user to tell you when they have sent.
3. When it ends it prints where `NOTES.md` is. Read it: notes, spot positions, file paths, generation settings and
   mask files.

**Rules**
- The notes are picture fixes. Do picture work from them only; ask the user before anything else.
- "Asked for" says whether to repaint now, give the plan first, or only use the notes.
- Never change the original pictures.
- Repaint: `python skills/inpaint-marker/scripts/marker.py repaint "package folder" --dry-run`, then without
  `--dry-run`. One picture at a time; no retries.
