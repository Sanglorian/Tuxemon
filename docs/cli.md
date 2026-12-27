# Tuxemon CLI Interface

This document describes the in‑game command‑line interface used for debugging, development, and direct game manipulation.

---

## Overview

The CLI interface allows direct execution of actions, conditions, and debugging commands while the game is running.  
It can modify game state, spawn items or monsters, and inspect map data.

Any action or condition available in map scripts is also available in the CLI.

---

## Enabling the CLI

Set `cli_enabled` to `true` under `game:` in `tuxemon.yaml`:

```yaml
game:
  cli_enabled: true
```

The file is in the `.tuxemon` folder in your home folder, and is created the first time you run the game.

Start the game from a terminal. Commands are typed there, at the `>` prompt, not in the game window.

---

## Commands

| Command | Description |
|--------|-------------|
| `help [command_name]` | Lists all commands or details for a specific command |
| `action <action_name> [params]` | Executes an EventAction (same syntax as map scripts) |
| `test <condition_name> [params]` | Tests an EventCondition |
| `random_encounter` | Starts a wild tuxemon battle |
| `trainer_battle <npc_slug>` | Starts a trainer battle |
| `print [variable]` | Prints a game variable, or all of them |
| `quit` | Quits the game |
| `whereami` | Prints the current map filename |
| `shell` | Opens a Python shell for advanced manipulation |

---

## Examples

### List all commands

```
> help
Available Options
=================
action  help  print  quit  random_encounter  shell  test  trainer_battle  whereami

Enter 'help [command]' for more info.
```

### Get help for a specific action

```
> help action teleport

    Teleport a character to a specific map and tile coordinates.

    If a screen transition is in progress, the teleport will be queued
    and executed at the apex of the transition.

    Script usage:
        .. code-block::

            teleport <character>,<map_name>,<x>,<y>

    Script parameters:
        character: Slug of the character to teleport.
        map_name: Name of the map to teleport to.
        x: X coordinate of the map to teleport to.
        y: Y coordinate of the map to teleport to.
```

### Teleport the player

```
> action teleport player,spyder_candy_town.tmx,8,3
```

### Test a condition and give an item

```
> test has_item player,potion
False
> action add_item potion,1
> test has_item player,potion
True
```

---

## Notes

The CLI interface is new and error messages may be limited.  
Use commands while the game is running and the player is on the world map.

- Separate parameters with commas, without spaces: `action add_monster budaye,10`.
- Leave out `is` and `not` when testing a condition.
- An action with a misspelled name is rejected, but one with missing parameters can crash the game. Check it first with `help action <action_name>`.
- Actions that wait for something to happen in the game can freeze it, because the game stops until the action finishes. `set_monster_level` is one of them.

For a full list of actions and conditions, see the scripting reference:

[https://tuxemon.readthedocs.io/en/latest/handcrafted/scripting.html](https://tuxemon.readthedocs.io/en/latest/handcrafted/scripting.html)
