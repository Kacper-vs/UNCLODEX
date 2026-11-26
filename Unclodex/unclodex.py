"""UNCLODEX - single-file command UI.  Docs and banner are inside this file; the icon is unclodex.ico.

  pip install textual textual-serve pywebview     (or:  python unclodex.py --install)
  python unclodex.py            native window (no console; rename to .pyw for zero flash)
  python unclodex.py --tui      run in the terminal instead
  python unclodex.py --console  native window, but stay attached to this console (debugging)
  python unclodex.py --embed-logo logo.txt   bake your logo .txt into this file
  python unclodex.py --doctor   check what is installed / found (window, icon, logo)
  python unclodex.py --terminal-profile      Windows Terminal profile with the UNCLODEX tab icon

Optional, next to this file:  logo.txt (ASCII art background),
docs/<language>/<NN_topic>.md (extra or replacement docs).
The window icon is unclodex.ico: keep it in the same folder as this file.
"""
from __future__ import annotations

# --- bootstrap: runs before the third-party imports below, so --install works on a fresh machine ---
import importlib.util
import subprocess
import sys

if "--install" in sys.argv[1:]:
    raise SystemExit(subprocess.call(
        [sys.executable, "-m", "pip", "install", "textual", "textual-serve", "pywebview"]))
if importlib.util.find_spec("textual") is None:  # rich is installed together with textual
    _msg = "UNCLODEX needs a few packages first.\n\nRun this once:\n\n    python unclodex.py --install"
    if sys.stdout is None:  # no console (pythonw): show a message box instead
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, _msg, "UNCLODEX", 0x10)
    raise SystemExit(_msg)

import asyncio
import os
import platform
import random
import re
import shlex
import textwrap
import time
from dataclasses import dataclass
from functools import lru_cache, partial
from pathlib import Path
from typing import Any, Callable, NamedTuple

from rich.cells import cell_len
from rich.markup import escape
from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import Hit, Hits, Provider
from textual.color import Color
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.strip import Strip
from textual.widgets import (Footer, Header, Input, Label, ListItem, ListView, Markdown,
                             OptionList, RichLog, Static)
from textual.widgets.option_list import Option

VERSION = "0.1.0"
APP_NAME = "UNCLODEX"                              # window title


def _find_beside(patterns: tuple[str, ...]) -> Path | None:
    """First file in this script's folder matching a pattern. Tolerates browser renames like 'unclodex (1).ico'."""
    folder = Path(__file__).resolve().parent
    for pat in patterns:
        hits = sorted(folder.glob(pat))
        if hits:
            return hits[0]
    return None


BUILTIN_LOGO = r"""
 _   _  _   _   ____  _       ___   ____   _____ __  __
| | | || \ | | / ___|| |     / _ \ |  _ \ | ____|\ \/ /
| | | ||  \| || |    | |    | | | || | | ||  _|   \  /
| |_| || |\  || |___ | |___ | |_| || |_| || |___  /  \
 \___/ |_| \_| \____||_____| \___/ |____/ |_____|/_/\_\
"""

MIN_LOGO_W = 24  # don't draw a logo smaller than this
HISTORY_FILE = Path.home() / ".local" / "state" / "unclodex" / "history"

CSS_TEXT = """
#sidebar { width: 24; border-right: tall $primary-darken-2; background: $panel; }
#sidebar.hidden { display: none; }
#sidebar-title { padding: 0 1; color: $text-muted; text-style: bold; }
#cmd-list { background: transparent; }
#main { width: 1fr; }
#log { height: 1fr; padding: 0 1; background: $surface; }
#prompt { dock: bottom; border: tall $accent; }
#prompt:focus { border: tall $success; }
MatrixScreen { background: black; }
#rain { width: 100%; height: 100%; }
TutorialScreen { align: center middle; }
#tut { width: 72; max-width: 95%; height: auto; max-height: 92%; border: round $accent;
      background: $surface; padding: 1 2; }
#tut-step { color: $accent; text-style: bold; }
#tut-hint { color: $text-muted; margin-top: 1; }
DocsScreen { background: $surface; }
#docs-title { padding: 0 1; color: $text-muted; text-style: bold; background: $panel; }
#docs-body { height: 1fr; }
#langs { width: 18; border-right: tall $primary-darken-2; }
#topics { width: 28; border-right: tall $primary-darken-2; }
#scroll { width: 1fr; padding: 0 2; }
#langs:focus, #topics:focus, #scroll:focus { border-right: tall $accent; }
"""


# ======================= logo =======================
def load_logo_text(text: str) -> str:
    """Trim blank rows and the shared left margin from ASCII art."""
    lines = text.splitlines()
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    indent = min((len(l) - len(l.lstrip()) for l in lines if l.strip()), default=0)
    return "\n".join(l[indent:].rstrip() for l in lines)


def load_logo() -> str:
    f = _find_beside(("logo.txt", "logo*.txt"))
    try:
        return load_logo_text(f.read_text(encoding="utf-8")) if f else ""
    except OSError:
        return ""


LOGO = load_logo() or load_logo_text(BUILTIN_LOGO)
_lines = LOGO.splitlines()
LOGO_W = max((len(l) for l in _lines), default=0)
LOGO_ROWS = [l.ljust(LOGO_W) for l in _lines]
LOGO_H = len(LOGO_ROWS)

RAMP = " .,:;~-=+*^<>()[]{}#%@"  # light -> dark
DENS = {c: i / (len(RAMP) - 1) for i, c in enumerate(RAMP)}


@lru_cache(maxsize=16)
def scale_logo(w: int, h: int) -> tuple[str, ...]:
    """Shrink the art to fit w x h cells (never upscales). Block-samples the
    source and maps average ink density back onto the character ramp."""
    if not LOGO_ROWS:
        return ()
    f = min(w / LOGO_W, h / LOGO_H, 1.0)
    nw, nh = int(LOGO_W * f), int(LOGO_H * f)
    if nw < MIN_LOGO_W or nh < 4:
        return ()
    if f == 1.0:
        return tuple(LOGO_ROWS)
    out = []
    for ty in range(nh):
        y0 = ty * LOGO_H // nh
        y1 = max(y0 + 1, (ty + 1) * LOGO_H // nh)
        row = []
        for tx in range(nw):
            x0 = tx * LOGO_W // nw
            x1 = max(x0 + 1, (tx + 1) * LOGO_W // nw)
            vals = [DENS.get(c, 0.5) for r in LOGO_ROWS[y0:y1] for c in r[x0:x1]]
            d = 0.4 * max(vals) + 0.6 * sum(vals) / len(vals)
            row.append(RAMP[round(d * (len(RAMP) - 1))] if d > 0.12 else " ")
        out.append("".join(row))
    return tuple(out)


class BackdropLog(RichLog):
    """RichLog that draws the logo dimly behind its text (only in empty cells)."""

    show_logo = True

    def _dim_color(self):
        try:
            bg = self.background_colors[1]
            fg = Color.from_rich_color(self.rich_style.color)
            return bg.blend(fg, 0.14).rich_color
        except Exception:
            return "grey30"

    def logo_rows(self) -> tuple[str, ...]:
        return scale_logo(self.size.width, self.size.height) if self.show_logo else ()

    def render_line(self, y: int) -> Strip:
        strip = super().render_line(y)
        rows = self.logo_rows()
        if not rows:
            return strip
        width, height = self.size.width, self.size.height
        row = y - (height - len(rows)) // 2
        if not 0 <= row < len(rows):
            return strip
        art, left, color = rows[row], (width - len(rows[0])) // 2, self._dim_color()
        out, x = [], 0
        for seg in strip:
            style = seg.style
            for ch in seg.text:
                i = x - left
                a = art[i] if 0 <= i < len(art) else " "
                if ch == " " and a != " ":
                    out.append(Segment(a, Style(color=color, bgcolor=style.bgcolor if style else None)))
                else:
                    out.append(Segment(ch, style))
                x += cell_len(ch)
        return Strip(out, x)


# ======================= docs =======================
# Layout on disk (optional, overrides the built-in docs of the same topic):
#   docs/<language>/<NN_topic>.md      e.g. docs/python/02_loops.md
# Folder = language, file = topic, file contents = the info. The NN_ prefix sets the order.
DOCS_DIR = Path(__file__).with_name("docs")  # optional: extra / replacement docs

# Built-in starter docs, {language: {NN_topic: markdown}}. Same shape as the docs/ folder.
BUILTIN_DOCS = {
  'python': {
    '01_variables': r'''# Variables

A variable is a name that points to a value.

```python
name = "Kacper"
age = 17
price = 9.99
is_ready = True
print(name, age)
```

- Names are case-sensitive: `age` and `Age` are different variables.
- Use `snake_case` for names, like `user_name`.
- Python picks the type for you. Check it with `type(age)`.
- Common types: `str` (text), `int` (whole number), `float` (decimal), `bool` (True/False).
''',
    '02_loops': r'''# Loops

Repeat code without copy-pasting it.

```python
for i in range(3):
    print(i)          # 0, 1, 2

fruits = ["apple", "pear"]
for fruit in fruits:
    print(fruit)

n = 0
while n < 3:
    n += 1
```

- `for` goes through every item in a sequence.
- `while` repeats until its condition is false. Make sure it can end.
- `break` stops the loop, `continue` skips to the next round.
- `range(3)` gives 0, 1, 2 (it stops *before* 3).
''',
    '03_functions': r'''# Functions

A function is a named block of code you can reuse.

```python
def greet(name, excited=False):
    text = "Hello, " + name
    if excited:
        text += "!"
    return text

print(greet("Kacper"))
print(greet("Kacper", excited=True))
```

- `def` defines it, `return` hands a value back.
- `excited=False` is a default value, so that argument is optional.
- Indentation (4 spaces) shows what belongs inside the function.
- A function with no `return` gives back `None`.
''',
  },
  'javascript': {
    '01_variables': r'''# Variables

```javascript
const name = "Kacper";   // cannot be reassigned
let score = 0;           // can change
score = score + 1;
console.log(name, score);
```

- Prefer `const`; use `let` only when the value must change.
- Avoid `var`, it is the old way and has confusing scoping.
- Types: string, number, boolean, `null`, `undefined`, object, array.
- Use `camelCase` for names, like `userName`.
''',
    '02_functions': r'''# Functions

```javascript
function add(a, b) {
  return a + b;
}

const double = (x) => x * 2;   // arrow function

console.log(add(2, 3), double(4));
```

- Both forms do the same job; arrow functions are shorter.
- Functions are values: you can store them or pass them to other functions.
- `console.log` prints to the console.
''',
  },
  'c': {
    '01_hello_world': r'''# Hello World

```c
#include <stdio.h>

int main(void) {
    printf("Hello, world!\n");
    return 0;
}
```

- `#include <stdio.h>` brings in printing functions.
- `main` is where the program starts.
- Every statement ends with `;`.
- Compile and run: `gcc hello.c -o hello && ./hello`
''',
    '02_pointers': r'''# Pointers

A pointer stores the memory address of another variable.

```c
int x = 5;
int *p = &x;     // p holds the address of x

printf("%d\n", *p);   // 5  (read through the pointer)
*p = 10;              // x is now 10
```

- `&x` means "address of x".
- `*p` means "the value at the address in p".
- Never use a pointer that does not point at valid memory.
''',
  },
}

LANG_NAMES = {"cpp": "C++", "csharp": "C#", "js": "JavaScript", "javascript": "JavaScript",
              "ts": "TypeScript", "html": "HTML", "css": "CSS", "sql": "SQL", "c": "C"}


class Topic(NamedTuple):
    key: str
    title: str
    path: Path | None  # file on disk, or...
    text: str | None   # ...built-in markdown


def _clean(stem: str) -> str:
    return re.sub(r"^\d+[_-]", "", stem)


def lang_title(key: str) -> str:
    return LANG_NAMES.get(key.lower(), key.replace("_", " ").title())


def index_docs() -> dict[str, list[Topic]]:
    """Built-in docs + docs/ folder -> {language: [Topic, ...]}. Folder files replace same-named built-ins."""
    found: dict[str, dict[str, tuple[str, Topic]]] = {}

    def add(lang: str, stem: str, path: Path | None = None, text: str | None = None) -> None:
        key = _clean(stem).lower()
        title = _clean(stem).replace("_", " ").replace("-", " ").title()
        found.setdefault(lang.lower(), {})[key] = (stem, Topic(key, title, path, text))

    for lang, topics in BUILTIN_DOCS.items():
        for stem, text in topics.items():
            add(lang, stem, text=text)
    if DOCS_DIR.is_dir():
        for d in DOCS_DIR.iterdir():
            if d.is_dir() and not d.name.startswith(("_", ".")):
                for f in d.glob("*.md"):
                    add(d.name, f.stem, path=f)
    return {lang: [t for _, t in sorted(items.values(), key=lambda x: x[0])]
            for lang, items in sorted(found.items())}


def find_match(keys: list[str], q: str) -> int | None:
    """Index of the best match: exact, then prefix, then substring (case-insensitive)."""
    q = q.lower()
    for test in (lambda k: k == q, lambda k: k.startswith(q), lambda k: q in k):
        for i, k in enumerate(keys):
            if test(k.lower()):
                return i
    return None


class DocsScreen(Screen):
    """Three panes: languages -> topics -> info."""

    PANES = ("langs", "topics", "scroll")
    BINDINGS = [
        Binding("escape", "back", "Back"),
        Binding("left,h", "pane(-1)", "← → Panes"),
        Binding("right,l", "pane(1)", show=False),
    ]

    def __init__(self, docs: dict[str, list[Topic]], lang: str | None = None, topic: str | None = None) -> None:
        super().__init__()
        self.docs = docs
        self.lang_keys = list(docs)
        self.start = (lang, topic)
        self.cur_lang: str | None = None
        self.cur_key: tuple[str, str] | None = None

    def compose(self) -> ComposeResult:
        yield Static("DOCS   language → topic → info", id="docs-title")
        with Horizontal(id="docs-body"):
            yield OptionList(*[Option(Text(lang_title(k)), id=k) for k in self.lang_keys], id="langs")
            yield OptionList(id="topics")
            with VerticalScroll(id="scroll"):
                yield Markdown("", id="content")
        yield Footer()

    def on_mount(self) -> None:
        lang, topic = self.start
        self.query_one("#langs", OptionList).highlighted = self.lang_keys.index(lang or self.lang_keys[0])
        self.show_topics(lang or self.lang_keys[0], topic)
        self.query_one("#" + ("langs" if lang is None else "topics" if topic is None else "scroll")).focus()

    # ---------- content ----------
    def show_topics(self, lang: str, topic_key: str | None = None) -> None:
        self.cur_lang = lang
        topics = self.docs[lang]
        tl = self.query_one("#topics", OptionList)
        tl.clear_options()
        tl.add_options([Option(Text(t.title), id=t.key) for t in topics])
        keys = [t.key for t in topics]
        i = keys.index(topic_key) if topic_key in keys else 0
        tl.highlighted = i
        self.show_topic(topics[i])

    def show_topic(self, t: Topic) -> None:
        self.cur_key = (self.cur_lang, t.key)
        if t.text is not None:
            text = t.text
        else:
            try:
                text = t.path.read_text(encoding="utf-8")
            except OSError:
                text = f"# Error\n\nCould not read `{t.path.name}`."
        self.query_one("#content", Markdown).update(text)
        self.query_one("#scroll", VerticalScroll).scroll_home(animate=False)

    # ---------- events ----------
    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        oid, which = event.option.id, event.option_list.id
        if which == "langs" and oid != self.cur_lang:
            self.show_topics(oid)
        elif which == "topics" and (self.cur_lang, oid) != self.cur_key:
            t = next((t for t in self.docs[self.cur_lang] if t.key == oid), None)
            if t:
                self.show_topic(t)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.query_one("#topics" if event.option_list.id == "langs" else "#scroll").focus()

    # ---------- navigation ----------
    def _pane(self) -> int:
        fid = getattr(self.focused, "id", None)
        return self.PANES.index(fid) if fid in self.PANES else 2

    def action_pane(self, step: int) -> None:
        self.query_one("#" + self.PANES[max(0, min(2, self._pane() + step))]).focus()

    def action_back(self) -> None:
        if self._pane() == 0:
            self.app.pop_screen()
        else:
            self.action_pane(-1)


# ======================= tutorial =======================
NO_TUTORIAL = HISTORY_FILE.parent / "no_tutorial"  # exists = don't open on launch

TUTORIAL = [
    ("Welcome to UNCLODEX", """\
A terminal-style hub for learning **coding, electronics and app development**.
Everything here is free, human-made and works offline.

This quick tour takes about a minute. You can reopen it any time by typing `unclodex`."""),
    ("The prompt", """\
Type commands in the bar at the bottom and press **Enter**.

- **Tab** completes a command name
- **↑ / ↓** browses what you typed before
- `help` lists every command

Try typing `help` after this tour."""),
    ("Sidebar and palette", """\
The left sidebar lists all commands. Pick one with **Enter** or a click and it is placed in the prompt for you.

- **Ctrl+P** opens the command palette: search for any command by name
- **Ctrl+B** hides or shows the sidebar
- **F1** runs `help`"""),
    ("Docs", """\
Type `docs` to open the learning docs: **language → topic → info**.

- `docs python` jumps straight to a language
- `docs python loops` jumps straight to a topic
- **← / →** switch panes, **Esc** goes back"""),
    ("Make it yours", """\
- `theme` cycles the colour themes
- `bg` toggles the logo background
- `matrix`, `boot`, `about`, `say hi` are for fun, and `demo` runs a show of everything
- **Ctrl+L** clears the screen"""),
    ("You're ready", """\
- `run <command>` runs a shell command and shows its output
- `quit` or **Ctrl+Q** exits
- `unclodex` reopens this tour, `unclodex off` stops it opening on launch

Happy learning!"""),
]


def tutorial_enabled() -> bool:
    return not NO_TUTORIAL.exists()


def set_tutorial_enabled(on: bool) -> None:
    try:
        if on:
            NO_TUTORIAL.unlink(missing_ok=True)
        else:
            NO_TUTORIAL.parent.mkdir(parents=True, exist_ok=True)
            NO_TUTORIAL.touch()
    except OSError:
        pass


class TutorialScreen(ModalScreen[None]):
    """Step-by-step tour. Opens on launch (until switched off) and via the `unclodex` command."""

    BINDINGS = [
        Binding("right,enter,space", "next", "Next"),
        Binding("left,backspace", "prev", "Back"),
        Binding("escape", "close", "Skip"),
        Binding("n", "never", "Toggle launch"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.page = 0

    def compose(self) -> ComposeResult:
        with Vertical(id="tut"):
            yield Static(id="tut-step")
            yield Markdown(id="tut-body")
            yield Static(id="tut-hint")

    def on_mount(self) -> None:
        self.show_page()

    def show_page(self) -> None:
        title, body = TUTORIAL[self.page]
        n = len(TUTORIAL)
        dots = " ".join("●" if i == self.page else "○" for i in range(n))
        self.query_one("#tut-step", Static).update(f"{dots}   {self.page + 1}/{n}")
        self.query_one("#tut-body", Markdown).update(f"# {title}\n\n{body}")
        go = "finish" if self.page == n - 1 else "next"
        launch = "open on launch: off" if not tutorial_enabled() else "open on launch: on"
        self.query_one("#tut-hint", Static).update(
            f"[b]Enter[/] {go}  ·  [b]←[/] back  ·  [b]Esc[/] skip  ·  [b]n[/] {launch}")

    def action_next(self) -> None:
        if self.page >= len(TUTORIAL) - 1:
            self.dismiss()
        else:
            self.page += 1
            self.show_page()

    def action_prev(self) -> None:
        self.page = max(0, self.page - 1)
        self.show_page()

    def action_close(self) -> None:
        self.dismiss()

    def action_never(self) -> None:
        set_tutorial_enabled(not tutorial_enabled())
        self.show_page()


# ======================= show-off =======================
class MatrixScreen(Screen):
    """Digital rain. Any key exits, or it ends by itself."""

    CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789@#$%&*+=<>"
    STYLES = ([Style(color="white", bold=True)] + [Style(color="#9dff9d", bold=True)] * 3
              + [Style(color="#00d000")] * 5 + [Style(color="#008a00")] * 5
              + [Style(color="#004d00")] * 4)  # index = age of the character, 0 = head

    def __init__(self, seconds: float = 8.0) -> None:
        super().__init__()
        self.seconds = seconds
        self.dim = (0, 0)

    def compose(self) -> ComposeResult:
        yield Static(id="rain")

    def on_mount(self) -> None:
        self.set_interval(1 / 14, self.tick)
        self.set_timer(self.seconds, self.close)

    def on_key(self) -> None:
        self.close()

    def close(self) -> None:
        if self.app.screen is self:
            self.app.pop_screen()

    def tick(self) -> None:
        w, h = self.size.width, self.size.height
        if not w or not h:
            return
        if (w, h) != self.dim:  # first frame or resized
            self.dim = (w, h)
            self.age = [[99] * w for _ in range(h)]
            self.glyph = [[" "] * w for _ in range(h)]
            self.heads: list[int | None] = [None] * w
        for row in self.age:
            for c in range(w):
                if row[c] < 99:
                    row[c] += 1
        for c in range(w):
            y = self.heads[c]
            if y is None:
                if random.random() < 0.02:
                    self.heads[c] = 0
            elif y < h:
                self.age[y][c] = 0
                self.glyph[y][c] = random.choice(self.CHARS)
                self.heads[c] = y + 1
            else:
                self.heads[c] = None
        n = len(self.STYLES)
        t = Text(no_wrap=True, overflow="crop")
        for r in range(h):
            for c in range(w):
                a = self.age[r][c]
                t.append(self.glyph[r][c] if a < n else " ", self.STYLES[a] if a < n else None)
            if r < h - 1:
                t.append("\n")
        self.query_one("#rain", Static).update(t)


BOOT_LINES = [("core", "loading unclodex"), ("docs", "indexing {topics} topics"), ("themes", "5 loaded"),
              ("palette", "ready"), ("network", "not needed"), ("ai", "none. human-made only")]


async def _boot_task(app) -> None:
    topics = sum(len(v) for v in index_docs().values())
    app.write("[dim]UNCLODEX BIOS v" + VERSION + "[/]")
    for name, msg in BOOT_LINES:
        await asyncio.sleep(0.4)
        app.write(f"[bold green][ OK ][/] [bold]{name:<8}[/] {msg.format(topics=topics)}")
    await asyncio.sleep(0.5)
    app.write("[bold cyan]boot complete. type help.[/]")


DEMO = [  # (what gets typed, seconds to hold before the next step)
    ("boot", 4.0),
    ("about", 3.0),
    ("theme nord", 1.5),
    ("theme tokyo-night", 1.5),
    ("docs python loops", 4.5),
    ("matrix 4", 4.5),
    ("say learn to code. no ai needed.", 3.0),
    ("theme textual-dark", 1.0),
]


async def _demo_task(app) -> None:
    prompt = app.screen_stack[0].query_one(PromptInput)
    for line, hold in DEMO:
        while len(app.screen_stack) > 1:  # close any screen from the previous step
            await app.pop_screen()
        prompt.focus()
        for i in range(1, len(line) + 1):  # typing animation
            prompt.value = line[:i]
            prompt.cursor_position = i
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.35)
        prompt.value = ""
        await app.run_line(line)
        await asyncio.sleep(hold)
    while len(app.screen_stack) > 1:
        await app.pop_screen()


# ======================= commands =======================
@dataclass
class Command:
    name: str
    help: str
    handler: Callable[..., Any]
    aliases: tuple[str, ...] = ()


class Registry:
    def __init__(self) -> None:
        self._cmds: dict[str, Command] = {}

    def register(self, name: str, help: str = "", aliases: tuple[str, ...] = ()):
        def deco(fn):
            cmd = Command(name, help, fn, tuple(aliases))
            for key in (name, *aliases):
                self._cmds[key] = cmd
            return fn
        return deco

    def get(self, name: str) -> Command | None:
        return self._cmds.get(name)

    def names(self) -> list[str]:
        return sorted(self._cmds)

    def unique(self) -> list[Command]:
        return sorted({id(c): c for c in self._cmds.values()}.values(), key=lambda c: c.name)


registry = Registry()
THEMES = ["textual-dark", "nord", "gruvbox", "tokyo-night", "textual-light"]


@registry.register("help", "List all commands", aliases=("?",))
async def _help(app, args):
    for c in registry.unique():
        alias = f" [dim]({', '.join(c.aliases)})[/]" if c.aliases else ""
        app.write(f"  [bold cyan]{c.name:<10}[/] {escape(c.help)}{alias}")


@registry.register("clear", "Clear the log", aliases=("cls",))
async def _clear(app, args):
    app.clear_log()


@registry.register("echo", "Print arguments")
async def _echo(app, args):
    app.write(escape(" ".join(args)))


@registry.register("time", "Show current time")
async def _time(app, args):
    app.write(time.strftime("%Y-%m-%d %H:%M:%S %Z"))


@registry.register("sysinfo", "Show system info")
async def _sysinfo(app, args):
    app.write(f"os      {platform.system()} {platform.release()}")
    app.write(f"python  {platform.python_version()}")
    app.write(f"machine {platform.machine()}")


@registry.register("theme", "Cycle theme, or: theme <name>")
async def _theme(app, args):
    if args:
        name = args[0]
    else:
        i = THEMES.index(app.theme) if app.theme in THEMES else -1
        name = THEMES[(i + 1) % len(THEMES)]
    try:
        app.theme = name
        app.write(f"theme → [bold]{escape(name)}[/]")
    except Exception:
        app.write(f"[red]unknown theme[/] (try: {', '.join(THEMES)})")


@registry.register("bg", "Toggle the logo background", aliases=("logo",))
async def _bg(app, args):
    log = app.out_log
    log.show_logo = not log.show_logo
    log.refresh()
    if not log.show_logo:
        app.write("background logo off")
    elif not LOGO:
        app.write("[yellow]no logo.txt found next to unclodex.py[/]")
    elif not log.logo_rows():
        app.write("[yellow]log pane too small for the logo[/] - try a bigger window or ctrl+b")
    else:
        app.write(f"background logo on ({len(log.logo_rows()[0])}x{len(log.logo_rows())})")


@registry.register("docs", "Browse docs: docs [language] [topic]", aliases=("doc", "man"))
async def _docs(app, args):
    index = index_docs()
    if not index:
        app.write(f"[yellow]no docs found.[/] Create {escape(str(DOCS_DIR))}/<language>/<topic>.md")
        return
    keys = list(index)
    lang = topic = None
    if args:
        i = find_match(keys + [lang_title(k) for k in keys], args[0])
        i = None if i is None else i % len(keys)
        if i is None:
            app.write("[red]no such language.[/] available: " + ", ".join(lang_title(k) for k in keys))
            return
        lang = keys[i]
        if len(args) > 1:
            j = find_match([t.key for t in index[lang]], " ".join(args[1:]).replace(" ", "_"))
            if j is None:
                app.write("[red]no such topic.[/] available: " + ", ".join(t.key for t in index[lang]))
                return
            topic = index[lang][j].key
    app.push_screen(DocsScreen(index, lang, topic))


@registry.register("unclodex", "Tutorial: unclodex [on|off] (open on launch)", aliases=("tutorial", "tour"))
async def _unclodex(app, args):
    if args and args[0].lower() in ("on", "off"):
        on = args[0].lower() == "on"
        set_tutorial_enabled(on)
        app.write(f"tutorial on launch: [bold]{'on' if on else 'off'}[/]")
        return
    app.write("[green]Welcome to unclodex![/]")
    app.push_screen(TutorialScreen())


@registry.register("boot", "Fake boot sequence")
async def _boot(app, args):
    app.run_worker(_boot_task(app), group="fx", exclusive=True)


@registry.register("about", "System card, neofetch style", aliases=("neofetch",))
async def _about(app, args):
    idx = index_docs()
    m, sec = divmod(int(time.time() - app.started), 60)
    art = LOGO if LOGO_W <= 60 and LOGO_H <= 12 else "UNCLODEX"
    for line in art.splitlines():
        app.write(f"[bold cyan]{escape(line)}[/]")
    rows = [("os", f"{platform.system()} {platform.release()}"), ("python", platform.python_version()),
            ("commands", str(len(registry.unique()))),
            ("docs", f"{sum(len(v) for v in idx.values())} topics in {len(idx)} languages"),
            ("theme", app.theme),
            ("uptime", f"{m}m {sec}s")]
    for k, v in rows:
        app.write(f"[bold cyan]{k:<9}[/] {escape(str(v))}")


@registry.register("say", "Make the cat say something: say <text>")
async def _say(app, args):
    lines = textwrap.wrap(" ".join(args) or "learn something today", 36)
    w = max(len(l) for l in lines)
    if len(lines) == 1:
        body = [f"< {lines[0]} >"]
    else:
        body = ["/ " + lines[0].ljust(w) + " \\"]
        body += ["| " + l.ljust(w) + " |" for l in lines[1:-1]]
        body += ["\\ " + lines[-1].ljust(w) + " /"]
    out = [" " + "_" * (w + 2), *body, " " + "-" * (w + 2),
           r"   \   /\_/\ ", r"    \ ( o.o )", r"      > ^ <  "]
    for line in out:
        app.write(f"[bold yellow]{escape(line)}[/]")


@registry.register("matrix", "Digital rain: matrix [seconds]")
async def _matrix(app, args):
    try:
        secs = max(1.0, min(60.0, float(args[0]))) if args else 8.0
    except ValueError:
        secs = 8.0
    app.push_screen(MatrixScreen(secs))


@registry.register("demo", "Auto-run a showcase of everything (great for recording)")
async def _demo(app, args):
    app.run_worker(_demo_task(app), group="demo", exclusive=True)


@registry.register("history", "Show command history")
async def _history(app, args):
    for i, line in enumerate(app.history, 1):
        app.write(f"  [dim]{i:>3}[/] {escape(line)}")


@registry.register("run", "Run a shell command: run <cmd>", aliases=("sh", "!"))
async def _run(app, args):
    if not args:
        app.write("[yellow]usage:[/] run <shell command>")
        return
    proc = await asyncio.create_subprocess_shell(
        " ".join(args),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    assert proc.stdout is not None
    async for raw in proc.stdout:
        app.write(escape(raw.decode(errors="replace").rstrip("\n")))
    code = await proc.wait()
    app.write(f"[{'green' if code == 0 else 'red'}]exit {code}[/]")


@registry.register("quit", "Exit unclodex", aliases=("exit", "q"))
async def _quit(app, args):
    app.exit()


# ======================= UI pieces =======================
class UnclodexProvider(Provider):
    """Exposes every registered command in the Ctrl+P palette."""

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for cmd in registry.unique():
            score = matcher.match(cmd.name)
            if score > 0:
                yield Hit(score, matcher.highlight(cmd.name),
                          partial(self.app.run_line, cmd.name), help=cmd.help)


class PromptInput(Input):
    BINDINGS = [
        Binding("up", "history(-1)", show=False),
        Binding("down", "history(1)", show=False),
        Binding("tab", "complete", show=False),
    ]

    def __init__(self, **kw) -> None:
        super().__init__(placeholder="type a command…  (tab complete · ↑↓ history · ctrl+p palette)", **kw)
        self._pos = 0

    def action_history(self, step: int) -> None:
        hist = self.app.history
        if not hist:
            return
        self._pos = max(0, min(len(hist), self._pos + step))
        self.value = hist[self._pos] if self._pos < len(hist) else ""
        self.cursor_position = len(self.value)

    def action_complete(self) -> None:
        word = self.value.strip()
        if not word or " " in word:
            return
        matches = [n for n in registry.names() if n.startswith(word)]
        if not matches:
            return
        prefix = os.path.commonprefix(matches)
        if len(matches) > 1:
            self.app.write("[dim]" + "  ".join(matches) + "[/]")
        self.value = prefix + (" " if len(matches) == 1 else "")
        self.cursor_position = len(self.value)

    def reset_pos(self) -> None:
        self._pos = len(self.app.history)


# ======================= app =======================
class UnclodexApp(App):
    CSS = CSS_TEXT
    TITLE = "unclodex"
    SUB_TITLE = f"v{VERSION}"
    COMMANDS = App.COMMANDS | {UnclodexProvider}
    BINDINGS = [
        Binding("ctrl+l", "clear", "Clear"),
        Binding("ctrl+b", "toggle_sidebar", "Sidebar"),
        Binding("f1", "help", "Help"),
        Binding("ctrl+q", "quit", "Quit"),
    ]

    def __init__(self) -> None:
        super().__init__()
        self.history: list[str] = []
        self.started = time.time()

    # ---------- layout ----------
    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Horizontal():
            with Vertical(id="sidebar"):
                yield Static("COMMANDS", id="sidebar-title")
                yield ListView(*self.sidebar_items(), id="cmd-list")
            with Vertical(id="main"):
                yield BackdropLog(id="log", markup=True, wrap=True, highlight=True)
                yield PromptInput(id="prompt")
        yield Footer()

    def on_mount(self) -> None:
        try:
            self.history = HISTORY_FILE.read_text().splitlines()[-500:]
        except OSError:
            pass
        self.query_one(PromptInput).reset_pos()
        self.write("[bold cyan]unclodex[/] ready. Type [bold]help[/] to get started.")
        self.query_one(PromptInput).focus()
        if tutorial_enabled():
            self.push_screen(TutorialScreen())

    def sidebar_items(self) -> list[ListItem]:
        return [ListItem(Label(c.name), name=c.name) for c in registry.unique()]

    # ---------- output helpers (used by commands) ----------
    @property
    def out_log(self) -> RichLog:
        return self.screen_stack[0].query_one("#log", RichLog)

    def write(self, text: str) -> None:
        self.out_log.write(text)

    def clear_log(self) -> None:
        self.out_log.clear()

    # ---------- execution ----------
    async def run_line(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        self.write(f"[bold green]❯[/] {escape(line)}")
        if not self.history or self.history[-1] != line:
            self.history.append(line)
            try:
                HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
                HISTORY_FILE.write_text("\n".join(self.history[-500:]) + "\n")
            except OSError:
                pass
        try:
            parts = shlex.split(line)
        except ValueError as e:
            self.write(f"[red]parse error:[/] {escape(str(e))}")
            return
        cmd = registry.get(parts[0])
        if cmd is None:
            self.write(f"[red]unknown command:[/] {escape(parts[0])}  (try [bold]help[/])")
            return
        try:
            await cmd.handler(self, parts[1:])
        except Exception as e:  # keep the UI alive
            self.write(f"[red]error:[/] {escape(repr(e))}")

    # ---------- events & actions ----------
    async def on_input_submitted(self, event: Input.Submitted) -> None:
        event.input.value = ""
        await self.run_line(event.value)
        self.query_one(PromptInput).reset_pos()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        prompt = self.query_one(PromptInput)
        prompt.value = (event.item.name or "") + " "
        prompt.cursor_position = len(prompt.value)
        prompt.focus()

    def action_clear(self) -> None:
        self.clear_log()

    def action_toggle_sidebar(self) -> None:
        self.screen_stack[0].query_one("#sidebar").toggle_class("hidden")

    async def action_help(self) -> None:
        await self.run_line("help")


# ======================= launchers =======================
# default      -> native window (needs: pip install textual-serve pywebview)
# --tui        -> run in the terminal, as before
# --serve      -> internal: local web server the window connects to
def _python_exe() -> str:
    import sys
    exe = sys.executable
    if os.name == "nt" and exe.lower().endswith("pythonw.exe"):
        exe = exe[: -len("pythonw.exe")] + "python.exe"  # the app needs real stdio pipes
    return exe


def _tui_command() -> str:
    import shlex
    import subprocess
    argv = [_python_exe(), os.path.abspath(__file__), "--tui"]
    return subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)


def _notify(msg: str) -> None:
    """Print, and also show a message box on Windows when there is no console (pythonw)."""
    import sys
    if sys.stdout is not None:
        print(msg)
    if os.name == "nt" and (sys.stdout is None or not sys.stdout.isatty()):
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg, APP_NAME, 0x10)


def _icon_file() -> Path | None:
    """unclodex.ico next to this file (or any .ico there), else None."""
    return _find_beside(("unclodex.ico", "unclodex*.ico", "*.ico"))


def _set_win_icon(title: str, ico: Path | None, win=None) -> None:
    """Windows: put our .ico on the window (title bar + taskbar). pywebview can't do this on Windows by itself."""
    if os.name != "nt" or ico is None or not ico.is_file():
        return
    import ctypes
    from ctypes import c_size_t, c_uint, c_void_p
    try:
        win.events.shown.wait(10)  # wait until the window really exists
    except Exception:
        pass
    u = ctypes.windll.user32
    u.FindWindowW.restype = c_void_p
    u.LoadImageW.restype = c_void_p
    u.SendMessageW.argtypes = [c_void_p, c_uint, c_size_t, c_void_p]
    for pause in (0.1, 0.5, 0.9, 1.5):  # the window can reset its icon while opening, so apply a few times
        time.sleep(pause)
        try:  # 1) the WinForms window's own Icon property
            from System import Action
            from System.Drawing import Icon
            form = win.native
            form.Invoke(Action(lambda: setattr(form, "Icon", Icon(str(ico)))))
        except Exception:
            pass
        hwnd = u.FindWindowW(None, title)  # 2) plain Win32
        if hwnd:
            for size, which in ((16, 0), (32, 1)):  # ICON_SMALL (title bar), ICON_BIG (taskbar)
                handle = u.LoadImageW(None, str(ico), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
                if handle:
                    u.SendMessageW(hwnd, 0x80, which, handle)  # WM_SETICON


def run_tui() -> None:
    import sys
    if sys.stdout is not None and sys.stdout.isatty():
        sys.stdout.write(f"\033]0;{APP_NAME}\007")  # terminal tab title
        sys.stdout.flush()
    UnclodexApp().run()
    flag = os.environ.get("UNCLODEX_QUIT_FLAG")  # tells the window we quit (ctrl+q / quit)
    if flag:
        Path(flag).touch()


def run_server(port: int) -> None:
    from textual_serve.server import Server
    Server(_tui_command(), host="127.0.0.1", port=port, title=APP_NAME).serve()


def embed_logo(path: str) -> None:
    """Copy an ASCII-art .txt into this file as the built-in logo, so logo.txt is no longer needed."""
    try:
        text = load_logo_text(Path(path).read_text(encoding="utf-8"))
    except OSError as e:
        raise SystemExit(f"can't read {path}: {e}")
    if not text or '"""' in text:
        raise SystemExit("logo file is empty or contains a triple double-quote")
    me = Path(__file__)
    src = me.read_text(encoding="utf-8")
    new = re.sub(r'BUILTIN_LOGO = r""".*?"""', lambda m: 'BUILTIN_LOGO = r"""\n' + text + '\n"""',
                 src, count=1, flags=re.S)
    me.with_name(me.name + ".bak").write_text(src, encoding="utf-8")  # backup, just in case
    me.write_text(new, encoding="utf-8")
    print(f"logo embedded ({len(text.splitlines())} rows). backup: {me.name}.bak")


def install_terminal_profile() -> None:
    """Windows Terminal: add an 'UNCLODEX' profile (own tab icon + title) via a settings fragment.
    Your settings.json is not touched. A terminal tab icon can only come from a profile."""
    import json
    if os.name != "nt":
        raise SystemExit("Windows Terminal profiles only exist on Windows")
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    ico = base / "unclodex" / "unclodex.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    src = _icon_file()
    if not src:
        raise SystemExit("unclodex.ico not found - put it in the same folder as unclodex.py first")
    ico.write_bytes(src.read_bytes())  # stable copy, so the profile keeps working if you move the folder
    frag = base / "Microsoft" / "Windows Terminal" / "Fragments" / "unclodex" / "unclodex.json"
    frag.parent.mkdir(parents=True, exist_ok=True)
    frag.write_text(json.dumps({"profiles": [{
        "name": APP_NAME,
        "commandline": f'"{_python_exe()}" "{os.path.abspath(__file__)}" --tui',
        "startingDirectory": str(Path(__file__).resolve().parent),
        "icon": str(ico),
        "tabTitle": APP_NAME,
        "suppressApplicationTitle": True,
    }]}, indent=2), encoding="utf-8")
    print(f"profile written: {frag}\nclose ALL Windows Terminal windows, reopen, and pick '{APP_NAME}' from the tab dropdown (the arrow next to +).")


def doctor() -> None:
    """Print what this install can see, to find out why the window / icon / logo is not showing."""
    import importlib.util as iu
    import sys
    folder = Path(__file__).resolve().parent
    print(f"python   : {sys.executable}  ({platform.python_version()})")
    print(f"folder   : {folder}")
    for mod, why in (("textual", "the UI"), ("textual_serve", "window mode"), ("webview", "native window")):
        print(f"{mod:<13}: {'ok' if iu.find_spec(mod) else 'MISSING'}  ({why})")
    ico, logo = _icon_file(), _find_beside(("logo.txt", "logo*.txt"))
    print(f"icon     : {ico.name if ico else 'NOT FOUND - need unclodex.ico in the folder'}")
    print(f"logo     : {logo.name if logo else 'not found (using the built-in banner)'}")
    ok = all(iu.find_spec(m) for m in ("textual_serve", "webview"))
    print("mode     : " + ("native window" if ok else "NOT window mode - missing packages, run: python unclodex.py --install"))
    print("files here:", ", ".join(sorted(f.name for f in folder.iterdir() if f.is_file())))


def install_deps() -> None:
    import subprocess
    import sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "textual", "textual-serve", "pywebview"])


def run_window(detach: bool = True) -> None:
    import socket
    import subprocess
    import sys
    import tempfile
    import threading
    import webbrowser

    try:
        import textual_serve  # noqa: F401
    except ImportError:
        if sys.stdout is None:  # no console: nothing to fall back to
            return _notify("UNCLODEX window mode needs:\n\npip install textual-serve pywebview")
        _notify("window mode needs:  python unclodex.py --install\nstarting in the terminal instead...")
        return run_tui()
    try:
        import webview
    except ImportError:
        webview = None  # falls back to your browser
        _notify("pywebview is not installed, so UNCLODEX opens in your browser instead.\nFix:  python unclodex.py --install")

    if os.name == "nt":  # own taskbar identity, so the taskbar shows our icon, not python's
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("unclodex.app")
        except Exception:
            pass

    exe = sys.executable
    if detach and os.name == "nt" and sys.stdout is not None and exe.lower().endswith("python.exe"):
        pyw = exe[:-len("python.exe")] + "pythonw.exe"  # relaunch without a console and let this one close
        if os.path.exists(pyw):
            subprocess.Popen([pyw, os.path.abspath(__file__)], stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=0x00000008 | 0x00000200, close_fds=True)  # DETACHED | NEW_GROUP
            return

    with socket.socket() as sock:  # grab a free local port
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    flag = os.path.join(tempfile.gettempdir(), f"unclodex-{os.getpid()}.quit")
    if os.path.exists(flag):
        os.remove(flag)

    srv = subprocess.Popen(
        [_python_exe(), os.path.abspath(__file__), "--serve", "--port", str(port)],
        env={**os.environ, "UNCLODEX_QUIT_FLAG": flag},
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        for _ in range(100):  # wait up to ~20s for the server
            if srv.poll() is not None:
                raise RuntimeError("server failed to start (run: python unclodex.py --serve to see why)")
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.2)

        closed = threading.Event()
        if webview:
            ico = _icon_file()
            win = webview.create_window(APP_NAME, url, width=1280, height=800, background_color="#121212")
            win.events.closed += closed.set

            def watch() -> None:
                _set_win_icon(APP_NAME, ico, win)
                while not closed.is_set() and not os.path.exists(flag):
                    time.sleep(0.3)
                if not closed.is_set():
                    win.destroy()

            kw = {"icon": str(ico)} if ico else {}  # GTK/Qt use this one
            try:
                webview.start(watch, **kw)
            except TypeError:  # older pywebview without icon=
                webview.start(watch)
        else:
            webbrowser.open(url)
            while not os.path.exists(flag) and srv.poll() is None:
                time.sleep(0.5)
    finally:
        srv.terminate()
        if os.path.exists(flag):
            os.remove(flag)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(prog="unclodex")
    ap.add_argument("--tui", action="store_true", help="run in the terminal instead of a window")
    ap.add_argument("--console", action="store_true", help="open the window but stay attached to this console")
    ap.add_argument("--embed-logo", metavar="FILE", help="store FILE (your logo .txt) inside this script")
    ap.add_argument("--terminal-profile", action="store_true", help="add an UNCLODEX profile (tab icon) to Windows Terminal")
    ap.add_argument("--doctor", action="store_true", help="show what is installed / found, to debug the window, icon, logo")
    ap.add_argument("--install", action="store_true", help="pip install the window-mode dependencies")
    ap.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--port", type=int, default=8000, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.embed_logo:
        embed_logo(a.embed_logo)
    elif a.doctor:
        doctor()
    elif a.terminal_profile:
        install_terminal_profile()
    elif a.install:
        install_deps()
    elif a.serve:
        run_server(a.port)
    elif a.tui:
        run_tui()
    else:
        run_window(detach=not a.console)


if __name__ == "__main__":
    main()
