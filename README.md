# mdrun

Runnable markdown in the terminal. Step through a `.md` file's code blocks, run them in a
[cmux](https://cmux.com) split that keeps its shell state, and edit them inline.

[![mdrun demo](demo/poster.png)](demo/demo.mp4)

*Click the image to watch the 30-second demo.*

## Why

READMEs, runbooks and setup notes are full of shell snippets you copy and paste one by one.
mdrun lets you walk through them instead: pick a block, press Ctrl+Enter, and it runs in a
terminal pane beside the document. Every block goes to the same shell, so `cd`, exported
variables and activated environments carry over from one block to the next.

## Requirements

- macOS with [cmux](https://cmux.com). The runner pane is a cmux split, so mdrun must be
  started inside cmux.
- [uv](https://docs.astral.sh/uv/). The script declares its own dependencies
  ([Textual](https://textual.textualize.io)), and uv installs them on first run.

## Install

```sh
git clone https://github.com/saravanapriyanm/mdrun.git
cd mdrun
chmod +x mdrun.py
ln -s "$PWD/mdrun.py" /usr/local/bin/mdrun   # or anywhere on your PATH
```

## Usage

```sh
mdrun notes.md
```

The first run opens a terminal split on the right. Later runs reuse it. If you close it, the
next run opens a new one.

| Key | Action |
| --- | --- |
| `↑` / `↓` | Select the previous / next code block |
| `Ctrl+Enter` (or `r`) | Run the selected block in the runner pane |
| `Enter` | Edit the block inline |
| `e` | Edit the block in `$EDITOR` |
| `q` | Quit |

While editing inline:

| Key | Action |
| --- | --- |
| `Esc` | Save the change to the `.md` file |
| `Ctrl+Enter` | Save, then run |
| `Ctrl+G` | Discard the change |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |

Edits are written back into the markdown file. If the file changed on disk while you were
editing, the edit is not saved and you get an error instead.

## Notes

- Blocks are sent to the runner as shell input, whatever their language tag. A `python` block
  is typed into the shell, not run with `python`.
- Ctrl+Enter relies on the kitty keyboard protocol, which cmux supports. `r` does the same
  thing if your setup doesn't pass Ctrl+Enter through.
- Syntax highlighting while editing covers bash, Python, JavaScript, Go, Rust, JSON, YAML,
  TOML, SQL, HTML, CSS, Java, XML and Markdown.
