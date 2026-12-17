---
title: "kitty which-key popup"
document_type: "notes"
status: "active"
updated_at: "2026-12-18"
source_thread: "https://ampcode.com/threads/T-01a2859e-63e0-7665-8868-d19a20544b73"
related_files:
  - "dotfiles/kitty/which_key.py"
  - "dotfiles/kitty/which_key_ui.py"
  - "dotfiles/kitty/kitty.labels.toml"
  - "dotfiles/kitty/kitty.conf"
  - "dotfiles/kitty/ty.toml"
  - "dotfiles/kitty/pyrefly.toml"
handoff: >-
  Working on kitty 0.51.1 (dock) and the 1.0 nightly (float). The delay relies
  on the private Mappings._push_keyboard_mode; check it first if a kitty update
  breaks the popup. Delete typings/ once Nix ships kitty 1.0.
---

# kitty which-key popup

Pressing `ctrl+space` and pausing shows every `ctrl+space>…` binding in a
panel at the bottom of the tab, one level at a time, like which-key in Neovim
or Emacs. Typing a sequence quickly runs it without the panel ever appearing.
`kitty_mod+p` and `kitty_mod+a` get the same treatment for kitty's default
sequences.

## Using it

The `map ctrl+space>…` lines in `kitty.conf` are the only list of bindings. To
add a binding, add a `map` line; it shows up the next time the popup opens.
Optionally name it in `kitty.labels.toml`:

```toml
[labels]
"ctrl+space>g" = "git"          # names a group
"ctrl+space>g>l" = "lazygit log" # replaces the action text
```

In the popup, a bound key descends into a group or runs its action, Backspace
goes up a level (unless Backspace is bound at that level), and Esc closes it.
A red `!` marks a binding that can never fire because a later line overrides
it.

The mapping takes options before the prefix:

```conf
map ctrl+space kitten which_key.py [--style auto|float|dock|overlay] [--delay MS] [--float-spec SPEC ...] [PREFIX]
```

| Option | Default | Effect |
|---|---|---|
| `--style` | `auto` | `float`: modal popup over the tab (kitty 1.0 nightlies). `dock`: window docked to the bottom of the tab, which shrinks other windows while open (kitty 0.50+). `overlay`: covers the active window. `auto` picks the first the running kitty supports. |
| `--delay` | `250` | Milliseconds to wait before showing the popup; `0` shows it at once. |
| `--float-spec` | bottom center, 3 rows up, 90% wide, 99% opaque | Extra `launch --float-spec` settings for the float style. |
| `PREFIX` | `ctrl+space` | Which sequences to show; may itself be a sequence, such as `ctrl+space>g`. |

The `map ctrl+space kitten …` line must come after the `ctrl+space>…` lines:
kitty lets a later single-key mapping win over earlier sequences, which is how
the popup takes over the prefix.

## How it works

```text
ctrl+space
   │
   ▼
which_key.py (runs inside kitty, no UI)
   ├─ reads get_options().keyboard_modes['']  ── the live, parsed kitty.conf
   ├─ builds the tree under the prefix, resolving overrides and
   │  --when-focus-on like kitty's dispatcher; applies kitty.labels.toml
   └─ pushes a pending-sequence keyboard mode built from those bindings
          │
          ├─ sequence finished within --delay ──▶ kitty runs it natively; done
          │
          └─ still pending after --delay
                 ▼
             pops the mode, records the keys typed so far, opens the panel
                 ▼
             which_key_ui.py (kitten UI in a float, dock or overlay)
             draws one level, reads keys, returns the chosen action as JSON
                 ▼
             which_key.py runs it with boss.combine() in the original window
```

`which_key.py` is a `no_ui` kitten: kitty calls its `handle_result` in the
kitty process, so it can read the options and the window state directly. It
uses the same data the command palette reads; nothing parses `kitty.conf` text.

The tree builder (`build_level`) groups bindings key by key and picks the
binding kitty would act on with `pick()`, a copy of the rule in kitty's
`Mappings.matching_key_actions`: among the definitions for a key, a sequence
defined after the last single-key mapping wins, otherwise the last single key
wins. Losers are kept as `hidden` entries for the `!` note.

The delay works by putting kitty in the same state it is in after matching a
sequence prefix: a `__sequence__` keyboard mode whose keymap holds the rest of
each binding. Keys typed during the delay go through kitty's own dispatcher,
so they behave exactly like native sequences, including passing unknown keys
through to the program. When the timer fires and the mode is still on top,
`path_for()` replays the typed keys over the tree so the popup opens at the
level already reached.

`which_key_ui.py` gets the tree on stdin when kitty runs it as a kitten
(float, overlay). kitty 0.51.1 can run kittens only as overlays, so the dock
style launches it as an ordinary `--type=tab-dock` window with the tree in an
environment variable, collects the result the kitten prints on exit, and
registers a close action (which also keeps the dock out of saved sessions).

## Dependencies on kitty internals

Public: `get_options().keyboard_modes`, `boss.combine`, `launch`, the kitten
result protocol. Semi-public: `boss.run_kitten_with_metadata` and
`kitty.popups.popup_for_kitten`, which the command palette uses. Private:
`Mappings._push_keyboard_mode` for the delay; with `--delay 0` it is unused.
If a kitty update breaks the popup, try `--delay 0` first.

## Editor support

`ty.toml` and `pyrefly.toml` in this directory point the Python language
servers at the Nix kitty package (`~/.nix-profile/lib/kitty`), so imports such
as `from kitty.constants import config_dir` resolve. That package ships no
`.pyi` for the `fast_data_types` C extension, so `typings/kitty-stubs/` holds
a partial stub copied from the kitty 0.51.1 source. kitty 1.0 installs its own
`.pyi` files (changelog: "Include Python type stub files"); once Nix ships it,
delete `typings/` and the `typings` entry in `ty.toml`.

Pyrefly does not expand `~` and ignores partial stub packages, so its config
uses the absolute path and reads `fast_data_types` from the compiled module.
Pyright has its diagnostics disabled in the Neovim config and needs no setup.
