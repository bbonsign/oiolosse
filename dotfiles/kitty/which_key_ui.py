"""
The popup half of the which-key kitten. which_key.py builds the binding tree
inside kitty and runs this kitten in a modal floating window, a tab dock or an
overlay, passing the tree as JSON. The popup shows one level at a time, reads keys itself and
returns the chosen action, which which_key.py runs in the original window.
"""

import json
import math
import os
import sys
from typing import TYPE_CHECKING, Any, cast

from kittens.tui.handler import Handler
from kittens.tui.loop import Loop
from kittens.tui.operations import (
    clear_screen,
    set_cursor_visible,
    set_line_wrapping,
    styled,
)
from kitty.fast_data_types import wcswidth
from kitty.key_encoding import SHIFT, EventType, KeyEvent, parse_shortcut

if TYPE_CHECKING:
    from kitty.utils import ScreenSize

GAP = 3  # spaces between columns
MAX_CELL = 44  # widest a column may be, labels beyond it are truncated
ARROW = ' → '
SEPARATOR = ' › '


def cell_width(entries: list[dict[str, Any]]) -> tuple[int, int]:
    "Width of the key part and of a whole cell for one level"
    kw = max((wcswidth(e['key']) for e in entries), default=1)
    lw = max((wcswidth(display_label(e)) for e in entries), default=1)
    return kw, min(kw + len(ARROW) + lw, MAX_CELL)


def display_label(e: dict[str, Any]) -> str:
    return f"+{e['label']}" if e.get('children') is not None else e['label']


def grid_shape(entries: list[dict[str, Any]], width: int, max_rows: int = 0) -> tuple[int, int, int]:
    "Columns, rows and cell width for laying out entries in width cells"
    n = len(entries)
    if not n:
        return 1, 0, width
    _, cw = cell_width(entries)
    ncols = max(1, min(n, (width + GAP) // (cw + GAP)))
    rows = math.ceil(n / ncols)
    if max_rows and rows > max_rows:
        # Not enough rows: use more, narrower columns and truncate labels
        ncols = math.ceil(n / max_rows)
        rows = math.ceil(n / ncols)
        cw = max(4, (width + GAP) // ncols - GAP)
    return ncols, rows, cw


def notes_for(entries: list[dict[str, Any]]) -> list[str]:
    return [f"{e['key']} hides: {', '.join(e['hidden'])}" for e in entries if e.get('hidden')]


def truncate(text: str, width: int) -> str:
    if wcswidth(text) <= width:
        return text
    out = ''
    for ch in text:
        if wcswidth(out + ch) > width - 1:
            break
        out += ch
    return out + '…'


def pad(text: str, width: int, right: bool = False) -> str:
    fill = ' ' * max(0, width - wcswidth(text))
    return fill + text if right else text + fill


def is_modifier(ev: KeyEvent) -> bool:
    return ev.key.startswith(('LEFT_', 'RIGHT_', 'ISO_LEVEL')) or ev.key in ('CAPS_LOCK', 'NUM_LOCK', 'SCROLL_LOCK')


class WhichKey(Handler):
    def __init__(self, data: dict[str, Any]) -> None:
        self.data = data
        self.stack: list[dict[str, Any]] = [{'key': data['prefix'], 'children': data['tree']}]
        self.result: dict[str, Any] | None = None
        self.done = False
        for e in self.walk(data['tree']):
            e['parsed'] = parse_shortcut(e['spec'])
        # Start at the level reached by the keys typed before the popup opened
        for spec in data.get('path', ()):
            e = next((e for e in self.level if e['spec'] == spec and e.get('children') is not None), None)
            if e is None:
                break
            self.stack.append(e)

    def walk(self, entries: list[dict[str, Any]]) -> Any:
        for e in entries:
            yield e
            if e.get('children') is not None:
                yield from self.walk(e['children'])

    @property
    def level(self) -> list[dict[str, Any]]:
        return self.stack[-1]['children']

    def initialize(self) -> None:
        self.write(set_cursor_visible(False) + set_line_wrapping(False))
        self.draw_screen()

    def finalize(self) -> None:
        self.write(set_cursor_visible(True))

    def on_resize(self, new_size: Any) -> None:
        super().on_resize(new_size)
        self.draw_screen()

    def draw_screen(self) -> None:
        # kitty types screen_size as object outside its own source tree
        size = cast('ScreenSize', self.screen_size)
        cols, lines = size.cols, size.rows
        self.write(clear_screen())
        crumbs = SEPARATOR.join(s['key'] for s in self.stack)
        back = 'parent' if len(self.stack) > 1 else 'close'
        bound = {e['spec'] for e in self.level}
        help_parts = ['esc close']
        if 'backspace' not in bound:
            help_parts.append(f'⌫ {back}')
        help = '  '.join(help_parts)
        header = styled(' ' + crumbs, fg='blue', bold=True)
        gap = cols - wcswidth(' ' + crumbs) - wcswidth(help) - 1
        out = [header + ' ' * max(1, gap) + styled(help, dim=True)]

        entries = self.level
        notes = notes_for(entries) + list(self.data.get('errors', ()))
        grid_rows = max(1, lines - 1 - len(notes))
        ncols, rows, cw = grid_shape(entries, cols - 2, grid_rows)
        columns = [entries[c * rows : (c + 1) * rows] for c in range(ncols)]
        # Size each column to its own keys and labels, within the cell width
        widths = []
        for col in columns:
            kw, w = cell_width(col)
            kw = min(kw, max(1, cw - len(ARROW) - 4))  # leave room for some label
            widths.append((kw, min(w, cw)))
        for r in range(min(rows, grid_rows)):
            cells = [self.render_cell(col[r], kw, w) for col, (kw, w) in zip(columns, widths) if r < len(col)]
            out.append(' ' + (' ' * GAP).join(cells))
        for note in notes:
            out.append(styled(truncate(' ! ' + note, cols - 1), fg='red', dim=True))
        # No newline after the last line, which would scroll the header away
        self.write('\r\n'.join(out[:lines]))

    def render_cell(self, e: dict[str, Any], kw: int, cw: int) -> str:
        key = pad(truncate(e['key'], kw), kw, right=True)
        label = truncate(display_label(e), max(1, cw - kw - len(ARROW)))
        is_group = e.get('children') is not None
        ans = styled(key, fg='blue', bold=True) + styled(ARROW, dim=True)
        ans += styled(label, fg='magenta' if is_group else 'cyan')
        if e.get('hidden'):
            ans += styled('!', fg='red')
            label += '!'
        return ans + ' ' * max(0, cw - kw - len(ARROW) - wcswidth(label))

    def choose(self, e: dict[str, Any]) -> None:
        if e.get('children') is not None:
            self.stack.append(e)
            self.draw_screen()
        else:
            self.result = {'action': e['action']}
            self.quit_loop(0)

    def handle(self, ev: KeyEvent) -> None:
        for e in self.level:
            if ev.matches(e['parsed']):
                self.choose(e)
                return
        if ev.matches('escape') or ev.matches('ctrl+c') or ev.matches('ctrl+g'):
            self.quit_loop(1)
        elif ev.matches('backspace'):
            if len(self.stack) > 1:
                self.stack.pop()
                self.draw_screen()
            else:
                self.quit_loop(1)
        else:
            # Like kitty, an unknown key ends the sequence
            self.quit_loop(1)

    def on_key_event(self, key_event: KeyEvent, in_bracketed_paste: bool = False) -> None:  # pyrefly: ignore[bad-override]  # ty: ignore[incompatible-method-override]
        if key_event.type is EventType.RELEASE or is_modifier(key_event) or self.done:
            return
        self.handle(key_event)

    def quit_loop(self, return_code: int | None = None) -> None:
        self.done = True
        super().quit_loop(return_code)

    def on_text(self, text: str, in_bracketed_paste: bool = False) -> None:
        # Keys typed before the popup turned on the kitty keyboard protocol
        # arrive as plain text
        for ch in text:
            if self.done:
                return
            upper = ch.lower() != ch
            self.handle(KeyEvent(key=ch.lower(), shifted_key=ch if upper else '', mods=SHIFT if upper else 0, shift=upper, text=ch))

    def on_interrupt(self) -> None:
        self.quit_loop(1)

    on_eot = on_interrupt


def main(args: list[str]) -> dict[str, Any] | None:
    # A dock, launched like any window, gets the tree in the environment;
    # popups and overlays get it on stdin
    raw = os.environ.pop('KITTY_WHICH_KEY_DATA', None)
    if raw is None:
        raw = sys.stdin.read()
        sys.stdin.close()
    data = json.loads(raw)
    loop = Loop()
    handler = WhichKey(data)
    loop.loop(handler)
    return handler.result if loop.return_code == 0 else None


if __name__ == '__main__':
    main(sys.argv)
