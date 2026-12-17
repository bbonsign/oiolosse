"""
A which-key style popup for kitty key sequences.

Map a sequence prefix to this kitten after the sequences it should show:

    map ctrl+space kitten which_key.py [--style STYLE] [--delay MS] [--float-spec SPEC ...] [PREFIX]

The popup opens only when the sequence is not finished within --delay
milliseconds (default 250, 0 to open at once). Until then kitty handles the
keys as a normal sequence, and the popup opens at the level reached.

PREFIX defaults to ctrl+space and may itself be a sequence, such as
ctrl+space>g. The kitten builds the tree of sequences under PREFIX from the
live config, resolving overrides and --when-focus-on like kitty does, and shows
it at the bottom of the tab (which_key_ui.py). The chosen action runs in the
window that was active.

STYLE is one of: float, a modal popup floating over the tab (kitty 1.0
nightlies); dock, a window docked to the bottom of the tab, which shrinks the
other windows while it is open (kitty 0.50+); overlay, covering the active
window. The default, auto, picks the first one the running kitty supports.

Optional friendly labels live in kitty.labels.toml beside kitty.conf:

    [labels]
    "ctrl+space>g" = "git"
    "ctrl+space>g>j" = "jjui (overlay)"
"""

import os
import re
import tomllib
from collections.abc import Callable
from functools import partial
from typing import Any

from kittens.tui.handler import result_handler
from kitty.constants import config_dir
from kitty.fast_data_types import (
    GLFW_MOD_CONTROL,
    GLFW_MOD_SHIFT,
    SingleKey,
    add_timer,
    get_options,
    get_os_window_size,
)
from kitty.options.utils import KeyDefinition, parse_shortcut
from kitty.types import Shortcut

# Kitty puts this directory on sys.path only while it loads the kitten
from which_key_ui import grid_shape, notes_for

UI_KITTEN = "which_key_ui.py"
LABELS_FILE = "kitty.labels.toml"
DEFAULT_PREFIX = "ctrl+space"
CTRL_ICON = "󰘴"  # nerd font control key, as in which-key.nvim
# Bottom center of the tab, as wide as most of it; the height fits the tree.
# Nearly opaque, since kitty's popups let too much text underneath show through
DEFAULT_FLOAT_SPECS = ("anchor=bottom", "offset=0,-3", "opacity=0.99")
WIDTH_PERCENT = 90
MAX_HEIGHT_PERCENT = 45  # taller trees get more, narrower columns instead
STYLES = ("auto", "float", "dock", "overlay")
# Sequences finished within this time run without showing the popup
DEFAULT_DELAY_MS = 250

KeyId = tuple[int, int, bool]
Candidate = tuple[tuple[Any, ...], KeyDefinition]  # remaining keys, definition


def kid(k: Any) -> KeyId:
    return (k.mods, k.key, k.is_native)


def is_letter(k: Any) -> bool:
    return not k.is_native and ord("a") <= k.key <= ord("z")


def display_key(k: Any, kitty_mod: int) -> str:
    "Like which-key.nvim: ctrl+w as 󰘴 w, shift+g as G, ctrl+shift+w as 󰘴 W"
    mods = k.mods & ~GLFW_MOD_CONTROL
    if mods == GLFW_MOD_SHIFT and is_letter(k):
        text = chr(k.key).upper()
    else:
        rest = SingleKey(mods=mods, key=k.key, is_native=k.is_native)
        text = Shortcut((rest,)).human_repr(kitty_mod)
    return f"{CTRL_ICON} {text}" if k.mods & GLFW_MOD_CONTROL else text


def match_spec(k: Any) -> str:
    "The key with its real modifiers, in the form the popup's key matching parses"
    return Shortcut(
        (SingleKey(mods=k.mods, key=k.key, is_native=k.is_native),)
    ).human_repr(0)


def split_sequence(text: str) -> list[str]:
    # Split on > except where > is itself the key, as in ctrl+space>> or shift+>
    return [p.strip() for p in re.split(r"(?<=[^+>\s])\s*>", text.strip()) if p.strip()]


def parse_sequence(text: str, kitty_mod: int) -> tuple[KeyId, ...]:
    return tuple(
        kid(parse_shortcut(p).resolve_kitty_mod(kitty_mod))
        for p in split_sequence(text)
    )


def load_labels(kitty_mod: int) -> tuple[dict[tuple[KeyId, ...], str], list[str]]:
    path = os.path.join(config_dir, LABELS_FILE)
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f).get("labels", {})
    except FileNotFoundError:
        return {}, []
    except Exception as e:
        return {}, [f"{LABELS_FILE}: {e}"]
    labels, errors = {}, []
    for seq, label in raw.items():
        if not isinstance(label, str):
            continue
        try:
            labels[parse_sequence(seq, kitty_mod)] = label.strip()
        except Exception:
            errors.append(f"{LABELS_FILE}: cannot parse {seq!r}")
    return labels, errors


def short_action(definition: str) -> str:
    # Hide --option=value noise, such as in launch --type=tab --cwd=current btop
    return (
        " ".join(t for t in definition.split() if not re.fullmatch(r"--[\w-]+=\S*", t))
        or definition
    )


def pick(items: list[Candidate]) -> list[Candidate]:
    """
    The definitions kitty acts on for one key, from those that apply in
    definition order. Mirrors Mappings.matching_key_actions(): a sequence
    defined after the last single key wins over it, otherwise the last single
    key wins, and among sequences only those with the last one's
    --when-focus-on remain.
    """
    if any(rest for rest, _ in items):
        last = max((i for i, (rest, _) in enumerate(items) if not rest), default=-1)
        if last > -1:
            items = items[last:] if last == len(items) - 1 else items[last + 1 :]
        q = items[-1][1].options.when_focus_on
        return [x for x in items if x[1].options.when_focus_on == q]
    return items[-1:]


def sort_key(k: Any) -> tuple[Any, ...]:
    name = Shortcut((SingleKey(key=k.key, is_native=k.is_native),)).human_repr(0)
    # Capitals sort right after their lowercase key, as in g G h
    mods = k.mods & ~GLFW_MOD_SHIFT if is_letter(k) else k.mods
    return (
        bin(mods).count("1"),
        mods,
        0 if len(name) == 1 and name.isalnum() else 1,
        name.lower(),
        k.mods,
        name,
    )


def build_level(
    cands: list[Candidate],
    path: tuple[KeyId, ...],
    labels: dict[tuple[KeyId, ...], str],
    kitty_mod: int,
) -> list[dict[str, Any]]:
    groups: dict[KeyId, tuple[Any, list[Candidate]]] = {}
    for rest, d in cands:
        groups.setdefault(kid(rest[0]), (rest[0], []))[1].append((rest[1:], d))
    entries = []
    for key_id, (k, items) in sorted(groups.items(), key=lambda kv: sort_key(kv[1][0])):
        chosen = pick(items)
        kpath = path + (key_id,)
        entry: dict[str, Any] = {
            "key": display_key(k, kitty_mod),
            "spec": match_spec(k),
        }
        hidden = [
            short_action(d.definition)
            for rest, d in items
            if not rest and all(d is not c for _, c in chosen)
        ]
        if hidden:
            entry["hidden"] = hidden
        if len(chosen) == 1 and not chosen[0][0]:
            d = chosen[0][1]
            entry["action"] = d.definition
            entry["label"] = labels.get(kpath, short_action(d.definition))
        else:
            entry["children"] = build_level(
                [c for c in chosen if c[0]], kpath, labels, kitty_mod
            )
            entry["label"] = labels.get(kpath, f"{len(entry['children'])} keys")
        entries.append(entry)
    return entries


def collect(
    opts: Any, prefix_ids: tuple[KeyId, ...], applies: Callable[[KeyDefinition], bool]
) -> list[Candidate]:
    "The sequences under the prefix, with the keys after the prefix"
    cands: list[Candidate] = []
    for trigger, defs in opts.keyboard_modes[""].keymap.items():
        for d in defs:
            if not d.is_sequence or not applies(d):
                continue
            keys = (trigger,) + d.rest
            if (
                len(keys) > len(prefix_ids)
                and tuple(kid(k) for k in keys[: len(prefix_ids)]) == prefix_ids
            ):
                cands.append((keys[len(prefix_ids) :], d))
    return cands


def build_tree(
    opts: Any, prefix: str, applies: Callable[[KeyDefinition], bool]
) -> dict[str, Any]:
    kitty_mod = opts.kitty_mod
    prefix_ids = parse_sequence(prefix, kitty_mod)
    labels, errors = load_labels(kitty_mod)
    cands = collect(opts, prefix_ids, applies)
    return {
        "prefix": prefix,
        "tree": build_level(cands, prefix_ids, labels, kitty_mod),
        "errors": errors,
    }


def path_for(cands: list[Candidate], events: list[Any]) -> list[str]:
    """
    The keys of the level the pressed events lead to, matched like kitty
    matches them, as specs the popup understands
    """
    from kitty.keys import get_shortcut

    path = []
    for ev in events:
        keymap: dict[Any, list[KeyDefinition]] = {}
        rest_of: dict[int, tuple[Any, ...]] = {}
        for rest, d in cands:
            keymap.setdefault(rest[0], []).append(d)
            rest_of[id(d)] = rest
        hit = get_shortcut(keymap, ev)
        if not hit:
            break
        # A shifted fallback match returns a new list, so find the key by member
        key = next(k for k, v in keymap.items() if any(d is hit[0] for d in v))
        chosen = pick([(rest_of[id(d)][1:], d) for d in hit])
        cands = [c for c in chosen if c[0]]
        if not cands:
            break
        path.append(match_spec(key))
    return path


def popup_height(data: dict[str, Any], width: int) -> int:
    "Rows for the largest level: the header, the grid and its notes"

    def levels(entries: list[dict[str, Any]]) -> Any:
        yield entries
        for e in entries:
            if e.get("children") is not None:
                yield from levels(e["children"])

    rows = max(
        grid_shape(lvl, width - 2)[1] + len(notes_for(lvl))
        for lvl in levels(data["tree"])
    )
    return 1 + max(1, rows) + len(data["errors"])


def run_action(target_window_id: int, action: str, timer_id: int | None) -> None:
    from kitty.boss import get_boss

    boss = get_boss()
    boss.combine(action, boss.window_id_map.get(target_window_id))


def on_popup_result(data: dict[str, Any], target_window_id: int, boss: Any) -> None:
    if data and (action := data.get("action")):
        # Run the action on the next tick, once the popup has closed
        add_timer(partial(run_action, target_window_id, action), 0, False)


def supports_tab_dock() -> bool:
    from kitty.launch import parse_launch_args

    try:
        parse_launch_args(["--type=tab-dock", "true"])
    except ValueError:
        return False
    return True


def open_dock(boss: Any, w: Any, data: str, height: int) -> None:
    """
    Run the popup in a dock at the bottom of the tab. Kitty runs kittens only
    in overlays and popups, so launch the dock like any window and collect the
    result the kitten reports when it exits.
    """
    from kitty.constants import kitty_exe
    from kitty.launch import launch, parse_launch_args

    spec = parse_launch_args(
        [
            "--type=tab-dock",
            "--dock-edge=bottom",
            f"--dock-size={height}",
            "--title=which-key",
            kitty_exe(),
            "+runpy",
            "from kittens.runner import main; main()",
            config_dir,
            UI_KITTEN,
        ]
    )
    env = {"KITTY_WHICH_KEY_DATA": data, "PYTHONWARNINGS": "ignore"}
    dock = launch(boss, spec.opts, spec.args, target_tab=w.tabref(), base_env=env)
    if dock is None:
        return
    result: dict[str, Any] = {}
    dock.add_kitten_result_processor(lambda win, res: result.update(res or {}))
    # Closing actions also keep the dock out of saved sessions
    dock.actions_on_close.append(lambda win: on_popup_result(result, w.id, boss))


def main(args: list[str]) -> None:
    raise SystemExit(
        "Run this kitten from a kitty.conf mapping: map ctrl+space kitten which_key.py"
    )


@result_handler(no_ui=True)
def handle_result(
    args: list[str], answer: Any, target_window_id: int, boss: Any
) -> None:
    try:
        from kitty.popups import popup_for_kitten  # ty: ignore[import-not-found]
    except ImportError:  # kitty without floating windows
        popup_for_kitten = None

    rest = args[1:]
    specs: list[str] = []
    style = "auto"
    delay = DEFAULT_DELAY_MS
    while rest and rest[0].startswith(("--float-spec", "--style", "--delay")):
        opt, eq, val = rest[0].partition("=")
        if not eq and len(rest) > 1:
            val, rest = rest[1], rest[2:]
        else:
            rest = rest[1:]
        if opt == "--style":
            style = val
        elif opt == "--delay":
            try:
                delay = max(0, int(val))
            except ValueError:
                boss.show_error("which_key", f"--delay must be milliseconds, not {val!r}")
                return
        else:
            specs.append(val)
    if style not in STYLES:
        boss.show_error("which_key", f"--style must be one of: {', '.join(STYLES)}")
        return
    prefix = " ".join(rest) or DEFAULT_PREFIX

    w = boss.window_id_map.get(target_window_id) or boss.active_window
    if w is None:
        return

    def applies(d: KeyDefinition) -> bool:
        if not d.options.when_focus_on:
            return True
        try:
            return w in boss.match_windows(d.options.when_focus_on)
        except Exception:
            return False

    try:
        data = build_tree(get_options(), prefix, applies)
    except Exception as e:
        boss.show_error("which_key", f"Could not read the mappings for {prefix}: {e}")
        return
    if not data["tree"]:
        boss.show_error("which_key", f"No key sequences start with {prefix}")
        return

    if delay:
        opts = get_options()
        cands = collect(opts, parse_sequence(prefix, opts.kitty_mod), applies)
        mode = start_pending_sequence(boss, cands)

        def on_delay(timer_id: int | None) -> None:
            stack = boss.mappings.keyboard_mode_stack
            if not stack or stack[-1] is not mode:
                return  # kitty finished or cancelled the sequence in time
            data["path"] = path_for(cands, list(mode.sequence_keys or ()))
            boss.mappings.pop_keyboard_mode()
            target = boss.window_id_map.get(w.id)
            if target is not None:
                open_popup(boss, target, data, style, specs, popup_for_kitten)

        add_timer(on_delay, delay / 1000, False)
        return
    open_popup(boss, w, data, style, specs, popup_for_kitten)


def start_pending_sequence(boss: Any, cands: list[Candidate]) -> Any:
    """
    Put kitty in the middle of the sequences under the prefix, as if it had
    matched the prefix itself, so keys typed before the popup opens run
    natively, and unknown keys pass through to the program as kitty does
    """
    from kitty.options.utils import KeyboardMode

    mode = KeyboardMode("__sequence__")
    mode.on_action = "end"
    mode.sequence_keys = []  # the keys pressed after the prefix
    mode.timeout = 0  # the popup replaces kitty's map_timeout
    for rest, d in cands:
        mode.keymap[rest[0]].append(
            KeyDefinition(True, d.trigger, rest[1:], d.definition, d.options)
        )
    boss.mappings._push_keyboard_mode(mode)
    return mode


def open_popup(
    boss: Any,
    w: Any,
    data: dict[str, Any],
    style: str,
    specs: list[str],
    popup_for_kitten: Any,
) -> None:
    import json

    if style == "auto":
        if popup_for_kitten is not None:
            style = "float"
        else:
            style = "dock" if supports_tab_dock() else "overlay"
    elif style == "float" and popup_for_kitten is None:
        style = "dock" if supports_tab_dock() else "overlay"

    size = get_os_window_size(w.os_window_id)
    if size:
        cols = size["framebuffer_width"] // max(1, size["cell_width"])
        lines = size["framebuffer_height"] // max(1, size["cell_height"])
    else:
        cols, lines = w.screen.columns, w.screen.lines
    width = cols * WIDTH_PERCENT // 100 if style == "float" else cols
    height = min(
        popup_height(data, width - 2), max(6, lines * MAX_HEIGHT_PERCENT // 100)
    )

    if style == "dock":
        open_dock(boss, w, json.dumps(data), height)
        return
    kw: dict[str, Any] = {}
    if style == "float":
        kw = {
            "floating": popup_for_kitten(
                *DEFAULT_FLOAT_SPECS, f"size={WIDTH_PERCENT}%x{height}", *specs
            ),
            "float_over_tab": True,
        }
    boss.run_kitten_with_metadata(
        UI_KITTEN,
        input_data=json.dumps(data),
        window=w,
        custom_callback=on_popup_result,
        **kw,
    )
