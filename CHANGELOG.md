# Guyanonymous' Inpaint Marker: Changelog

Newest version first.

## v1.2 (2026-12-24): first public release

- Packaged as a Claude Code plugin and as a plain skill folder.
- Sent marks are saved in `InpaintMarker` in your home folder; change it with `--returns` or `INPAINT_MARKER_RETURNS`.
- Instructions for other AI tools (`AGENTS.md`) and a self-test (`tests/`).

## v1.1 (2026-12-24)

- Typing `fix` or `inpaint` as the only word on a line opens the marker.

## v1 (2026-12-24)

- Marking page: box, outline and brush spots with a note each, a note for the whole picture, undo, zoom.
- Send back: copies of the pictures under their own names, their settings, numbered previews, masks and notes.
- Repaint of the marked spots through the AUTOMATIC1111-style API of Forge and others, one picture at a time.
