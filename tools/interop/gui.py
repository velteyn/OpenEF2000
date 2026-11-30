#!/usr/bin/env python3
"""gui.py -- parse and render the EF2000 GUI description files.

`gui\\*.gui` is a declarative text DSL (not a binary format).  A file declares a
`picture` (the 640x400 backdrop, an ILBM), then a series of `window` blocks,
each containing `icon` widgets with geometry, palette colours, text in three
languages and script hooks:

    startup InitMainMenu
    picture newgui03

    window debrief
    xpos 0
    ypos 30
    xsize 272
    ysize 175
    title english Mission Debrief

    icon nextflight
    text NEXT
    xpos 214
    ypos 0
    xsize 50
    ysize 20
    bkd 10
    box 10
    select click
    call click
    routine gpwNextFlight

Colours are single indices into `colours\\gui.col`.  Icon coordinates are
relative to their window.

Usage:
  gui.py DID.DAT --list
  gui.py DID.DAT gui\\mainmenu.gui --dump
  gui.py DID.DAT gui\\mainmenu.gui --out menu.png
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from PIL import Image, ImageDraw, ImageFont

from tactcom_dir import Archive, decode

SCREEN_W, SCREEN_H = 640, 400


# ---------------------------------------------------------------------------
# model
# ---------------------------------------------------------------------------


@dataclass
class Widget:
    kind: str = "icon"
    name: str = ""
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    box: Optional[int] = None
    bkd: Optional[int] = None
    boxs: Optional[int] = None
    bkds: Optional[int] = None
    line: Optional[int] = None
    textlen: Optional[int] = None
    textpos: str = "left"
    text: Dict[str, str] = field(default_factory=dict)
    select: str = ""
    unselect: str = ""
    call: str = ""
    routine: str = ""
    key: str = ""
    esg: str = ""
    submenu: str = ""
    ret: str = ""
    disable: bool = False
    open: bool = False


@dataclass
class Window:
    name: str = ""
    x: int = 0
    y: int = 0
    w: int = 0
    h: int = 0
    work_w: int = 0
    work_h: int = 0
    title: Dict[str, str] = field(default_factory=dict)
    moveable: bool = False
    close: bool = False
    open: bool = False
    box: Optional[int] = None
    bkd: Optional[int] = None
    children: List[Widget] = field(default_factory=list)


@dataclass
class Gui:
    startup: str = ""
    picture: str = ""
    screens: List[str] = field(default_factory=list)
    windows: List[Window] = field(default_factory=list)


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------

_INT_FIELDS = {
    "xpos": "x",
    "ypos": "y",
    "xsize": "w",
    "ysize": "h",
    "box": "box",
    "bkd": "bkd",
    "boxs": "boxs",
    "bkds": "bkds",
    "line": "line",
    "textlen": "textlen",
}
_LANG = {"english": "en", "englis": "en", "french": "fr", "german": "de"}


def _lang(token: str) -> Optional[str]:
    return _LANG.get(token.lower()[:7])


def parse(text: str) -> Gui:
    gui = Gui()
    window: Optional[Window] = None
    widget: Optional[Widget] = None
    target = None  # current property target

    for raw in text.splitlines():
        line = raw.split(";", 1)[0].strip().rstrip("\\").strip()
        if not line:
            continue
        # The DSL accepts both `xpos 0` and `xpos=0` (some files use one,
        # some the other, and a few mix them in the same block).
        first = line.split()[0]
        if "=" in first and not first.endswith("="):
            key, _, value = first.partition("=")
            rest = line[len(first):].strip()
            line = f"{key} {value} {rest}".strip()
        parts = line.split()
        head = parts[0].lower()

        # -- block openers -------------------------------------------------
        if head == "window" and len(parts) > 1:
            window = Window(name=parts[1])
            gui.windows.append(window)
            widget = None
            target = window
            continue
        if head == "icon" and len(parts) > 1:
            if window is None:
                window = Window(name="<implicit>")
                gui.windows.append(window)
            # A widget that omits xpos/ypos/xsize/ysize inherits them from the
            # previous icon in the same window; that is how the label/value
            # rows in `debrief` and the LEAD..FOUR row are laid out.
            widget = Widget(name=parts[1])
            if window.children:
                prev = window.children[-1]
                widget.x, widget.y = prev.x, prev.y
                widget.w, widget.h = prev.w, prev.h
            window.children.append(widget)
            target = widget
            continue
        if head in ("menu", "window", "icon") and "=" in line and len(parts) == 2:
            # already normalised above, but keep the guard for `menu=NAME`
            pass
        if head == "screen" and len(parts) > 1:
            gui.screens.append(parts[1])
            continue
        if head == "task" and len(parts) > 1:
            gui.screens.append(parts[1])
            continue
        if head == "startup" and len(parts) > 1:
            gui.startup = parts[1]
            continue
        if head == "picture" and len(parts) > 1:
            gui.picture = parts[1]
            continue
        if head == "spritedef":
            continue

        if target is None:
            continue

        # -- geometry ------------------------------------------------------
        if head in _INT_FIELDS and len(parts) > 1:
            try:
                setattr(target, _INT_FIELDS[head], int(parts[1], 0))
            except ValueError:
                pass
            continue
        if head == "workxsize" and len(parts) > 1 and isinstance(target, Window):
            target.work_w = int(parts[1], 0)
            continue
        if head == "workysize" and len(parts) > 1 and isinstance(target, Window):
            target.work_h = int(parts[1], 0)
            continue

        # -- text ----------------------------------------------------------
        if head in ("text", "title") and len(parts) >= 2:
            dest = target.text if head == "text" else target.title
            if not isinstance(dest, dict):
                continue
            lang = _lang(parts[1])
            if lang is None:
                # `text LEAD` / `title plane`: no language token means English.
                dest["en"] = line.split(None, 1)[1]
            else:
                dest[lang] = line.split(None, 2)[2] if len(parts) > 2 else ""
            continue
        if head == "textpos" and len(parts) > 1:
            target.textpos = parts[1].lower()
            continue

        # -- behaviour -----------------------------------------------------
        if head == "select" and len(parts) > 1:
            target.select = parts[1]
            continue
        if head == "unselect" and len(parts) > 1:
            target.unselect = parts[1]
            continue
        if head == "call" and len(parts) > 1:
            target.call = parts[1]
            continue
        if head == "routine" and len(parts) > 1:
            target.routine = parts[1]
            continue
        if head == "key" and len(parts) > 1:
            target.key = parts[1]
            continue
        if head == "esg" and len(parts) > 1:
            target.esg = parts[1]
            continue
        if head == "submenu" and len(parts) > 1:
            target.submenu = parts[1]
            continue
        if head == "return" and len(parts) > 1:
            target.ret = parts[1]
            continue
        if head == "disable":
            target.disable = True
            continue
        if head in ("open", "openwindow"):
            if isinstance(target, Widget):
                target.open = True
            elif isinstance(target, Window):
                # `open` means the window is visible when the screen loads.
                target.open = True
            continue
        if head == "moveable":
            if isinstance(target, Window):
                target.moveable = True
            continue
        if head == "close":
            if isinstance(target, Window):
                target.close = True
            continue
        # everything else (nojump, closewindow, yscroll, ...) is behaviour we
        # do not model yet.
    return gui


# ---------------------------------------------------------------------------
# archive helpers
# ---------------------------------------------------------------------------


def load_text(archive: Archive, path: str) -> str:
    """`path` is like ``gui\\mainmenu.gui``."""
    directory, _, leaf = path.replace("/", "\\").rpartition("\\")
    stem, dot, ext = leaf.rpartition(".")
    entry = archive.resolve(stem, directory + "\\" if directory else "", "." + ext)
    if entry is None:
        raise SystemExit(f"{path}: not found")
    data, _storage, _note = decode(archive, entry)
    return data.decode("latin-1")


def load_ilbm(archive: Archive, path: str) -> Optional[Image.Image]:
    import ilbm

    directory, _, leaf = path.replace("/", "\\").rpartition("\\")
    stem, dot, ext = leaf.rpartition(".")
    entry = archive.resolve(stem, directory + "\\" if directory else "", "." + ext)
    if entry is None:
        return None
    data, _storage, _note = decode(archive, entry)
    tmp = "/tmp/opencode/_gui_picture.lbm"
    with open(tmp, "wb") as handle:
        handle.write(data)
    try:
        return ilbm.decode_ilbm(tmp).convert("RGB")
    except Exception:
        return None


def load_palette(archive: Archive, name: str = "gui"):
    entry = archive.resolve(name, "colours\\", ".col")
    if entry is None:
        return [(0, 0, 0)] * 256
    data, _storage, _note = decode(archive, entry)
    scale = 255 / 63 if max(data) <= 63 else 1.0
    return [
        (
            int(data[i * 3] * scale),
            int(data[i * 3 + 1] * scale),
            int(data[i * 3 + 2] * scale),
        )
        for i in range(256)
    ]


# ---------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------


def _rect(widget, x0: int, y0: int):
    w = widget.w if widget.w else 60
    h = widget.h if widget.h else 12
    return (x0 + widget.x, y0 + widget.y, x0 + widget.x + w, y0 + widget.y + h)


#! Colour index 0 in `box`/`bkd` means "hollow": the files annotate it as such
#! (`bkd 0  ; hollow`), so it must not be drawn as black.
HOLLOW = 0


def render(gui: Gui, palette, picture: Optional[Image.Image],
           only: Optional[str] = None) -> Image.Image:
    image = Image.new("RGB", (SCREEN_W, SCREEN_H), palette[0])
    if picture is not None:
        image.paste(picture.resize((SCREEN_W, SCREEN_H)))
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.load_default()
    except Exception:
        font = None

    def colour(index, fallback):
        if index is None:
            return fallback
        return palette[index & 0xFF]

    def panel(box, fill, bevel=True):
        """A raised DOS-style panel: dark outline, light top-left edge."""
        left, top, right, bottom = box
        if fill is not None and fill != HOLLOW:
            draw.rectangle((left + 1, top + 1, right - 1, bottom - 1),
                           fill=palette[fill & 0xFF])
        if bevel:
            draw.rectangle((left, top, right, bottom), outline=palette[8])
            draw.line((left + 1, top + 1, right - 1, top + 1), fill=palette[14])
            draw.line((left + 1, top + 1, left + 1, bottom - 1), fill=palette[14])
            draw.line((left + 1, bottom - 1, right - 1, bottom - 1), fill=palette[9])
            draw.line((right - 1, top + 1, right - 1, bottom - 1), fill=palette[9])

    for win in gui.windows:
        # Only windows the file marks as open are visible; the rest are opened
        # on demand (debrief, credits, quit confirmation, ...).  `menu` is the
        # always-present title bar and is opened by the system.
        if only is not None:
            if win.name != only:
                continue
        elif not (win.open or win.name == "menu"):
            continue
        if not (win.w and win.h):
            continue
        x0, y0 = win.x, win.y
        box = (x0, y0, x0 + win.w - 1, y0 + win.h - 1)
        # Windows are the visible "panels": title bar plus a raised frame.
        panel(box, win.bkd if win.bkd is not None else 10)
        if win.title.get("en"):
            draw.rectangle((x0 + 2, y0 + 2, x0 + win.w - 3, y0 + 14), fill=palette[11])
            draw.text((x0 + 5, y0 + 3), win.title["en"], fill=palette[15], font=font)

        for widget in win.children:
            if widget.disable:
                continue
            left, top, right, bottom = _rect(widget, x0, y0)
            if widget.bkd is not None and widget.bkd != HOLLOW:
                draw.rectangle((left, top, right, bottom), fill=colour(widget.bkd, palette[10]))
            if widget.line is not None and widget.line != HOLLOW:
                draw.line((left, top, right, top), fill=colour(widget.line, palette[8]))
            if widget.box is not None and widget.box != HOLLOW:
                draw.rectangle((left, top, right, bottom), outline=colour(widget.box, palette[12]))
            label = widget.text.get("en")
            if label:
                if font is not None:
                    width = draw.textlength(label, font=font)
                else:
                    width = 6 * len(label)
                if widget.textpos == "centre":
                    tx = left + max((right - left - width) / 2, 0)
                elif widget.textpos == "right":
                    tx = right - width - 2
                else:
                    tx = left + 2
                draw.text((tx, top + 1), label, fill=palette[15], font=font)
    return image


# ---------------------------------------------------------------------------
# cli
# ---------------------------------------------------------------------------


def dump(gui: Gui) -> None:
    print(f"startup  {gui.startup}")
    print(f"picture  {gui.picture}")
    print(f"windows  {len(gui.windows)}")
    for win in gui.windows:
        print(f"  window {win.name!r} at {win.x},{win.y} size {win.w}x{win.h}"
              f" title={win.title.get('en', '')!r} icons={len(win.children)}")
        for widget in win.children:
            label = widget.text.get("en", "")
            extra = ""
            if widget.routine:
                extra += f" routine={widget.routine}"
            if widget.submenu:
                extra += f" submenu={widget.submenu}"
            print(f"    icon {widget.name!r} {widget.x},{widget.y} {widget.w}x{widget.h}"
                  f" text={label!r}{extra}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive")
    parser.add_argument("gui", nargs="?", default="gui\\mainmenu.gui")
    parser.add_argument("--list", action="store_true", help="list GUI description files")
    parser.add_argument("--dump", action="store_true", help="print the parsed widget tree")
    parser.add_argument("--out", help="render to PNG")
    parser.add_argument("--window", help="render only this window (even if closed)")
    parser.add_argument("--pal", default="gui", help="palette name (default: gui)")
    args = parser.parse_args(argv)

    archive = Archive(args.archive)
    palette = load_palette(archive, args.pal)

    if args.list:
        names = ["mainmenu", "missplan", "summary", "weapons", "pickweap", "players",
                 "campaign", "camp", "custom", "system", "arcade", "arcade2", "multi",
                 "network", "net", "gnet", "simul", "simul2", "intro", "loading",
                 "col", "directp", "rxmiss", "txmiss", "menu", "ef2000"]
        for name in names:
            entry = archive.resolve(name, "gui\\", ".gui")
            if entry is not None:
                print(f"  gui\\{name}.gui  entry {entry.index}  {entry.size} B stored")
        return 0

    text = load_text(archive, args.gui)
    gui = parse(text)

    if args.dump:
        dump(gui)

    if args.out:
        picture = None
        if gui.picture:
            for directory in ("iff\\256\\", "gui\\", "iff\\"):
                picture = load_ilbm(archive, f"{directory}{gui.picture}.lbm")
                if picture is not None:
                    break
        image = render(gui, palette, picture, only=args.window)
        image.save(args.out)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
