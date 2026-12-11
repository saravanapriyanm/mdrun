#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["textual[syntax]>=8"]
# ///
"""mdrun: browse a markdown file's code blocks and run them in a cmux split.

up/down   select code block
ctrl+enter / r   run block in the runner pane (same pane every time)
enter     edit block inline; esc saves, ctrl+enter saves and runs, ctrl+g discards
e         edit block in $EDITOR
q         quit
Edits are written back to the .md file.
"""
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from rich.markdown import Markdown
from rich.syntax import Syntax
from textual.app import App
from textual.binding import Binding
from textual.containers import VerticalScroll
from textual.widgets import Footer, Static, TextArea

LANG = {"sh": "bash", "shell": "bash", "zsh": "bash", "console": "bash", "py": "python",
        "js": "javascript", "ts": "javascript", "yml": "yaml", "rs": "rust"}
FENCE = re.compile(r"^\s*(```+|~~~+)\s*([\w+-]*)")


def parse(lines):
    """Split markdown lines into segments: ("text", str) or ("code", lang, code, start, end).
    start/end are the line indexes of the opening and closing fences."""
    segs, buf, i = [], [], 0
    while i < len(lines):
        m = FENCE.match(lines[i])
        if not m:
            buf.append(lines[i])
            i += 1
            continue
        fence, lang = m.group(1), m.group(2)
        j = i + 1
        while j < len(lines) and not lines[j].strip().startswith(fence):
            j += 1
        if buf:
            segs.append(("text", "\n".join(buf)))
            buf = []
        segs.append(("code", lang, "\n".join(lines[i + 1 : j]), i, j))  # j == len(lines) if unclosed
        i = j + 1
    if buf:
        segs.append(("text", "\n".join(buf)))
    return segs


def cmux(*args):
    return subprocess.run(["cmux", *args], capture_output=True, text=True)


class MdRun(App):
    CSS = """
    .code { border: round $panel-lighten-2; margin: 0 1; }
    .code.-selected { border: heavy $accent; }
    .text { margin: 0 1; }
    TextArea { height: auto; max-height: 30; margin: 0 1; border: heavy $success; }
    """
    BINDINGS = [
        Binding("up", "move(-1)", "prev", priority=True),
        Binding("down", "move(1)", "next", priority=True),
        Binding("ctrl+enter", "run", "run", priority=True),
        Binding("r", "run", "run", show=False),
        Binding("enter", "edit", "edit", priority=True),
        Binding("e", "edit_external", "$EDITOR"),
        Binding("escape", "done", "save", priority=True),
        Binding("ctrl+g", "discard", "discard", priority=True),
        Binding("q", "quit", "quit"),
    ]

    def __init__(self, path):
        super().__init__()
        self.path = Path(path)
        self.sel = 0
        self.runner = None  # cmux surface ref of the runner pane
        self.editor = None  # TextArea while editing inline

    def compose(self):
        yield VerticalScroll(id="doc")
        yield Footer()

    def on_mount(self):
        self.title = self.path.name
        self.load()
        if os.environ.get("CMUX_SURFACE_ID"):
            self.call_after_refresh(self.open_runner)  # open the runner beside us up front

    def open_runner(self):
        try:
            self.new_runner()
        except (RuntimeError, FileNotFoundError) as e:
            self.notify(f"runner pane failed: {e}", severity="error")

    def load(self):
        self.lines = self.path.read_text().splitlines()
        self.segs = parse(self.lines)
        self.blocks = [s for s in self.segs if s[0] == "code"]
        doc = self.query_one("#doc")
        doc.remove_children()
        self.code_widgets = []
        for s in self.segs:
            if s[0] == "text":
                doc.mount(Static(Markdown(s[1]), classes="text"))
            else:
                w = Static(Syntax(s[2], s[1] or "text", background_color="default"), classes="code")
                w.border_title = s[1] or None
                self.code_widgets.append(w)
                doc.mount(w)
        self.sel = min(self.sel, max(len(self.blocks) - 1, 0))
        self.call_after_refresh(self.select, self.sel)

    def check_action(self, action, parameters):
        # While editing, only esc / ctrl+enter are ours; other keys fall through to the TextArea.
        if action == "run":
            return True
        return (action in ("done", "discard")) == (self.editor is not None)

    def select(self, i):
        if not self.code_widgets:
            return
        self.code_widgets[self.sel].remove_class("-selected")
        self.sel = max(0, min(i, len(self.code_widgets) - 1))
        w = self.code_widgets[self.sel]
        w.add_class("-selected")
        self.query_one("#doc").scroll_to_widget(w, animate=False)

    def action_move(self, d):
        self.select(self.sel + d)

    def new_runner(self):
        # Split from our own surface so the runner opens beside this TUI.
        r = cmux("new-split", "right", "--focus", "false")
        m = re.search(r"surface:\d+", r.stdout)
        if not m:
            raise RuntimeError(r.stderr.strip() or r.stdout.strip() or "new-split failed")
        self.runner = m.group(0)
        # Wait for the prompt: a paste sent before zle starts (no bracketed paste yet)
        # runs line by line.
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if cmux("read-screen", "--surface", self.runner).stdout.strip():
                time.sleep(0.2)  # ponytail: prompt drawn ~= zle up; slack for the line editor
                return
            time.sleep(0.1)

    def send(self, code):
        # --paste: no escape interpretation, multi-line arrives as one paste; then Enter runs it.
        r = cmux("send", "--surface", self.runner, "--paste", code)
        if r.returncode == 0:
            r = cmux("send-key", "--surface", self.runner, "enter")
        return r

    def action_run(self):
        if self.editor:
            self.action_done()
        if not self.blocks:
            return
        code = self.blocks[self.sel][2]
        try:
            if not self.runner:
                self.new_runner()
            r = self.send(code)
            if r.returncode != 0:  # runner pane closed: make a new one
                self.new_runner()
                r = self.send(code)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip())
        except (RuntimeError, FileNotFoundError) as e:
            self.notify(f"run failed: {e}", severity="error")

    def action_edit(self):
        if not self.blocks:
            return
        lang = self.blocks[self.sel][1]
        ta = TextArea.code_editor(self.blocks[self.sel][2], soft_wrap=True)
        lang = LANG.get(lang, lang)
        if lang in ta.available_languages:
            ta.language = lang
        ta.border_title = "editing - esc save, ctrl+enter save+run, ctrl+g discard"
        w = self.code_widgets[self.sel]
        self.query_one("#doc").mount(ta, after=w)
        w.display = False
        ta.focus()
        self.editor = ta

    def close_editor(self):
        text = self.editor.text.rstrip("\n")
        self.editor.remove()
        self.code_widgets[self.sel].display = True
        self.editor = None
        return text

    def action_done(self):
        if self.editor:
            self.save_block(self.close_editor())

    def action_discard(self):
        if self.editor:
            self.close_editor()

    def action_edit_external(self):
        if not self.blocks:
            return
        lang, code = self.blocks[self.sel][1:3]
        ext = {"bash": "sh", "shell": "sh", "zsh": "sh", "python": "py"}.get(lang, lang or "txt")
        with tempfile.NamedTemporaryFile("w", suffix=f".{ext}", delete=False) as f:
            f.write(code + "\n" if code else "")
            tmp = f.name
        with self.suspend():
            subprocess.run([*os.environ.get("EDITOR", "vi").split(), tmp])
        new = Path(tmp).read_text().rstrip("\n")
        os.unlink(tmp)
        self.save_block(new)

    def save_block(self, new):
        _, _, code, start, end = self.blocks[self.sel]
        if new == code:
            return
        # Re-read the file in case it changed on disk, then splice the block body.
        lines = self.path.read_text().splitlines()
        if lines[start + 1 : end] != code.split("\n") and not (code == "" and start + 1 == end):
            self.notify("file changed on disk; edit not saved", severity="error")
            return
        lines[start + 1 : end] = new.split("\n") if new else []
        self.path.write_text("\n".join(lines) + "\n")
        self.load()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: mdrun FILE.md")
    if not os.environ.get("CMUX_SURFACE_ID"):
        print("warning: not inside cmux; running blocks will fail", file=sys.stderr)
    MdRun(sys.argv[1]).run()
