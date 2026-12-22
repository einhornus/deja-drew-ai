# Plugin integration plan

Goal: install DejaDrew with one command in as many agents as possible, straight from this
GitHub repository. Claude Code comes first. No PyPI and no third-party directory.

Status, 2026-12-22: phases 1 and 2 are implemented. The rest is proposed.

## What the user does

| Who | Command |
|---|---|
| Claude Code user who has uv | `claude plugin install dejadrew --marketplace einhornus/deja-drew-ai` |
| Anyone, Windows | `irm https://raw.githubusercontent.com/einhornus/deja-drew-ai/main/install.ps1 \| iex` |
| Anyone, macOS or Linux | `curl -LsSf https://raw.githubusercontent.com/einhornus/deja-drew-ai/main/install.sh \| sh` |

The script needs nothing installed beforehand: no Python, git, Node or uv. It finds the agents on
the machine, sets up each one, and asks for the OpenRouter key once. The user then restarts the
agent and asks for a storyboard.

## Design

Every agent gets the same three things. Only the registration differs.

1. **The MCP server**, unchanged in role: stdio, local, stateless.
2. **One skill**, `skills/dejadrew/SKILL.md`: when to use DejaDrew, the core rules in full, and what
   to do when the tools are missing. See "How the agent gets the rules".
3. **One key file**, `~/.dejadrew/.env`, read by the server whichever agent starts it.

There are two ways in:

```
Claude Code plugin                     install.ps1 / install.sh
  repo root is the plugin                installs uv if missing
  uv runs the bundled source             uv tool install <GitHub zip>  -> dejadrew executable
                                         dejadrew install              -> registers each agent
```

### Decisions

| Decision | Why |
|---|---|
| The repo root is the plugin | The server source has to be inside the plugin, and it lives at the root. The plugin and server versions then always match. |
| Claude Code runs `uv run --project ${CLAUDE_PLUGIN_ROOT} --frozen` | It runs the bundled source with locked dependencies. The working directory stays the user's, so relative paths and a project `.env` still work. |
| The virtual environment stays inside the installed plugin version | An update gets its own environment and can't clash with files held open by another session. |
| Other agents get the absolute path of the `dejadrew` executable | Desktop apps often don't see PATH changes. It also starts without checking the network. |
| Install from the GitHub zip URL, not `git+https` | It doesn't need git. |
| Our own `dejadrew install`, not only `add-mcp` and `skills` from npm | Those need Node, don't store the key or download dependencies, and aren't documented to set the timeouts draws need. They remain the route for agents we don't handle ourselves. |
| No native Codex or Antigravity plugin for now | Their docs don't say how a bundled local server refers to its own folder. Direct registration avoids that. |

## How the agent gets the rules

The rules decide the quality of the images, so packaging must not weaken them. Today they are four
MCP resources (about 29,000 characters) that the agent is only asked to read. It can skip them, and
not every client can open resources. The new structure puts each rule where it is needed and
relies on the agent's memory as little as possible.

### Five layers

| Layer | When the agent sees it | What it holds |
|---|---|---|
| 1. Server instructions | Every session | Two or three sentences: what DejaDrew is, and to read the core before the first tool call. Covers clients without skills. |
| 2. Core | When the skill triggers, with no extra call. Without the skill: `get_guide("project")`. | How a project works, the order of work, the quality loop, and the key rules below |
| 3. Step guides | `get_guide(name)`, at the start of a step | Everything needed for that step |
| 4. Tool results | At the moment of use | The next step, the guide it needs, warnings about the prompt just written, and what to judge for each criterion |
| 5. Server checks | Always, whatever the agent has read | Errors for what must never happen |

A rule goes in the lowest layer that can carry it: if code can check it, code does. Text is for
judgement.

### Guides

| Guide | Read | Content |
|---|---|---|
| `project` (the core) | First, always | From today's `project.md`: abstractions, targets, order of work, quality loop, refusals. Plus the key rules. |
| `prompting` | Before the first prompt | Today's `prompting.md`, whole. Nearly every project writes element and scene prompts, so splitting it would only add calls. |
| `quality` | Before the first score | Today's `quality.md`, whole. The scale, severity tables and examples work together. |
| `style-creation` | Only when making a style | Unchanged |
| `reference` | When needed | From today's `project.md`: folder layout, status meanings, cache and rollback, common tasks |

### Key rules in the core

These cost the most when missed, so they are in view from the start:

1. A scene prompt says who, doing what, and where. It never says how an element looks or names a style.
2. Name elements exactly as their reference titles do, and list exactly the visible ones.
3. Keep pictures simple, and ask for no text unless the style allows it.
4. Finish and accept elements first, then key art, then scenes.
5. Look at every image *and* its comparison files before scoring. Reasoning, deviations, then score.
6. Stop at the first failed criterion. Edit for a local flaw, redraw for a broad one.
7. After a timeout, retry with the same seed. At `stop`, restore `best_seed`.
8. If a guide is no longer in view (a long session, a summarized conversation, a subagent), call
   `get_guide` again before writing prompts or scoring.

This is a summary. The step guides hold the full rules, and the core says so.

### Help at the moment of use

* **`add_element`, `add_scene`, `set_key_art`** return `warnings`, which never block:
  * a listed element isn't named in the prompt;
  * the prompt names an element of the project that isn't listed;
  * a style phrase ("in the style of", "watercolour");
  * colour words when the style is monochrome;
  * a request for text when the style forbids it.
* **Draw results** already list the criteria, thresholds and files to compare. Add the scoring order
  and each criterion's "Judge only ..." paragraph, taken from `quality.md` by the server so it can't
  differ from the guide. The full tables aren't repeated on every draw: with up to 15 attempts per
  element, that would crowd out the work.
* **`check_quality`** already rejects a score written before its reasoning or outside the band its
  deviations set. When it doesn't accept, it also returns the matching advice from "After the gate".

### One source

`dejadrew/rules/*.md` stays the only place rules are written. `SKILL.md` is generated: front matter,
then `project.md`, then the self-repair notes. The release check fails if it is out of date.

### Moving the text safely

1. Move sections word for word first, in a commit that changes no wording. Compare before and after
   to prove no rule was lost.
2. Then make wording changes, each one separate and tested.
3. Fix a wrong pointer on the way: the key art section of `prompting.md` says "like a scene prompt
   (below)", but that section is above it.

### Proving quality didn't drop

Compare the current setup (A) with the new one (B), same model and requests, at least five runs of
each case because agents vary. `claude plugin eval` may be able to run this; check it first.

| Case | Measured |
|---|---|
| Write the elements and scenes for a short story, up to `preview_request` | Guides read before the first prompt; order of work; prompt rules broken |
| The same with a monochrome style, and with a style that allows text | The special rules are followed |
| Score a fixed set of images with planted flaws, plus clean ones | Right accept or reject; flaw found, with the right severity |
| Continue a project after the conversation was summarized | Guide read again before scoring |

These cost agent tokens but no image credit: the prompt cases never draw, and the scoring cases use
a prepared project with cached images. Run them without an OpenRouter key so nothing can be billed.

**Release only if B is at least as good as A in every case.** If agents still score without reading
the guide, make `check_quality` ask for a short code printed in it. That is a fallback, because it
adds friction to every score.

### Results for phase 1

`tests/test_rules`, Claude Sonnet, 2026-12-22. "Old" is 0.2.0. The `get_guide` version was tested
without the skill, which comes in phase 2. "New" adds up several iterations of it.

| | Old | New |
|---|---|---|
| Right guides read first | 25 of 25 runs | 51 of 51 runs |
| Prompt faults per run, monochrome story | 0.8 (5 runs) | 0 (7 runs) |
| Prompt faults per run, story with text allowed | 0.2 (5 runs) | 0.2 (5 runs) |
| Right verdicts, eight images | 80 of 80 | 176 of 176 |
| Right verdicts after a summary | 10 of 10 | 34 of 34 |
| Score calls refused by the server, per eight-image run | 1.4 (10 runs) | 3.2 (22 runs) |

**Open: refused score calls.** Agents give 93 or 94 and list no deviation, which the scale does not
allow, and have to score again. Verdicts stay right, but it costs extra calls (about 10% more
usage in the scoring case). It varies a lot, from 0 to 8 in a run, in both versions. Neither the
text added to draw results nor the new project guide explains it alone, and repeating the scale
in the draw result or in the score field did not help. Look at it again with the skill in phase 2.

### Results for phase 2

The same test with the plugin's skill loaded, five runs of each case. The plugin's own server was
replaced by the test's, which cannot call the image model.

| | Old, 0.2.0 | With the skill |
|---|---|---|
| Right guides read first | 30 of 30 runs | 25 of 25 runs |
| Prompt faults per run, both stories | 0.5 | 0 |
| Right verdicts, eight images with obvious flaws | 80 of 80 | 40 of 40 |
| Right verdicts, five images with subtle flaws | 20 of 25 | 20 of 25 |
| Right verdicts after a summary | 10 of 10 | 10 of 10 |
| Refused score calls per eight-image run | 1.4 | 2.6 |

* The skill opened in all 10 writing runs, but in only 2 of 10 runs that asked to score a project.
  In the other 8 the agent called `get_guide("project")`, so it had the core rules either way. In
  the resume case it read only the `quality` guide, as before.
* **Open: a missing eye goes unnoticed.** Both versions accepted a hedgehog with one eye painted
  over in all five runs. The other two subtle flaws were caught every time. The checklist for
  `technical` never asks to count eyes, ears and limbs; try adding that.
* **Still open: refused score calls**, as in phase 1. The skill does not change it clearly.

## Phase 1: make the server portable

Useful to every agent, and needed before any packaging.

1. **Rules.** Build the structure above: `get_guide(name)`, the split of `project.md`, prompt
   warnings, and the additions to draw and `check_quality` results. Keep the resources for clients
   that use them. Server instructions, tool descriptions, `draw.py` and `quality.py` name the tool.
   Record the results of setup A before changing anything.
2. **Key lookup** in `config.py`, in this order: environment, nearest `.env`, `~/.dejadrew/.env`.
   Treat an empty value, or a literal `${...}` left by a client, as missing. Today an empty variable
   hides the `.env` file.
3. **`dejadrew key`.** Prompts without echo and writes `~/.dejadrew/.env`, readable by the user only.
   The "no key" error names this command. The agent must never ask for the key in chat.
4. **Bundled styles.** Move `styles/` to `dejadrew/styles/` and package it. `create_project` and
   `get_style` accept a style name as well as a path; an existing path wins. Add `list_styles`.
5. **Tool annotations.** Give each tool a title, `readOnlyHint` and `destructiveHint`, so clients can
   tell free lookups from draws that cost money.
6. **Safe retries.** A client may give up on a slow draw while the server is still paying for it.
   Hold a lock per project and cache key, so a retry with the same seed waits and then reads the
   cache. Tell the agent to retry with the *same* seed after a timeout. The lock must work across
   processes and expire if its owner dies.
7. **Absolute paths.** Tool descriptions ask for them, since the server's folder varies by agent.
8. **Restoring an edited image.** `check_quality` can name a `best_seed` that came from an edit.
   Drawing that seed again misses the cache, so it bills a new, different image. Make restoring work
   from the stored image whether it was drawn or edited, and correct the guides to match.

None of this may change the request text in `request.py`, which would make existing images stale.

Done when: an MCP client with no resource support can go from `list_styles` to `preview_request`,
`input_hash` is the same before and after for an existing project, and no rule was lost in the move.

## Phase 2: Claude Code plugin

New files:

```
.claude-plugin/plugin.json
.claude-plugin/marketplace.json     name "deja-drew-ai", one plugin, source "./"
skills/dejadrew/SKILL.md
uv.lock
```

The core of `plugin.json`:

```json
{
  "name": "dejadrew",
  "version": "0.3.0",
  "userConfig": {
    "openrouter_api_key": {
      "type": "string",
      "title": "OpenRouter API key",
      "description": "Pays for the image model. Leave empty to use ~/.dejadrew/.env.",
      "sensitive": true,
      "required": false
    }
  },
  "mcpServers": {
    "dejadrew": {
      "command": "uv",
      "args": ["run", "--project", "${CLAUDE_PLUGIN_ROOT}", "--frozen", "--no-dev", "dejadrew", "serve"],
      "env": { "OPENROUTER_API_KEY": "${user_config.openrouter_api_key}" }
    }
  }
}
```

The servers are declared inline because a root `.mcp.json` would also apply to anyone working in
this repository.

**The skill** triggers on storyboards, character sheets, key art, sprites and other image sets that
must match. It contains the core rules in full (generated, see "One source") and adds:

* pass absolute paths;
* open the returned `path` when the image isn't shown inline;
* agree on a budget with the user before a large batch;
* **self-repair:** if the tools are missing, check for uv, offer to install it, download the
  dependencies, then ask the user to reconnect in `/mcp`. If the key is missing, point to
  `/plugin configure` or `dejadrew key`.

Self-repair matters because the plugin command can't install uv, and Claude Code doesn't retry a
local server whose first start failed.

**Built and tested** on Windows with Claude Code 2.1.353, from a local git server:

* Install, and an update from 0.3.0 to 0.3.1, work. An update takes two commands, because
  `claude plugin update` alone does not look for new versions.
* The server starts inside a real session. With no key set it receives an empty value, falls back
  to the other places, and otherwise prints the command that stores the key.
* Without uv, Claude first saw only "failed to connect", never opened the skill, and offered to draw
  some other way. The skill's description now mentions that case, and in three of three runs Claude
  opened it and gave the right repair steps.
* After uv is installed, reconnecting in `/mcp` is not enough: Claude Code has to be restarted to see
  the new PATH. The skill says so.

**Not tested yet:** installing from GitHub itself (needs a push to `main`), letting Claude install
uv, a paid draw through the plugin, macOS and Linux.

Done when, on a machine without uv: the plugin installs, the skill leads the user to a working
server, one element is drawn, scored and accepted, and the quality comparison passes. Also check an update from one version to
the next, and what the server receives when the key is left empty.

## Phase 3: installer for the other agents

`dejadrew install [--agent NAME]... [--dry-run]` and `dejadrew uninstall`:

1. Detect agents by their executable or config folder, and list what will change.
2. Register the server, using the agent's own command where that covers what we need.
3. Copy the skill. `~/.agents/skills/dejadrew` serves several agents at once.
4. Ask for the key if none is stored.
5. Start the server once and list its tools, to prove it works.

| Agent | Server | Skill | Watch for |
|---|---|---|---|
| Claude Code | `claude plugin install` | in the plugin | Skip if already installed |
| Codex | `~/.codex/config.toml` | `~/.agents/skills` | Defaults are 10 s to start and 60 s per tool. Set `startup_timeout_sec = 60`, `tool_timeout_sec = 600`. |
| OpenCode | `opencode mcp add`, or `mcp.servers` in `~/.config/opencode/opencode.jsonc` | `~/.agents/skills` | The config may contain comments; keep them |
| Antigravity (IDE and CLI) | `~/.gemini/config/mcp_config.json` | `~/.gemini/config/skills` | Set `timeoutSeconds` |
| Hermes | `mcp_servers` in `~/.hermes/config.yaml` | `~/.hermes/skills` | Passes only listed variables, so it relies on the key file. Set `timeout`. |

Rules for editing config files: back up first, touch only the `dejadrew` entry, write atomically,
and be safe to run twice. If a file can't be parsed, leave it alone and print the snippet to paste.
The key never goes into an agent's config.

`install.ps1` and `install.sh` stay tiny: install uv if missing, run `uv tool install --force` on the
zip, then `dejadrew install`. All real logic is in Python.

**Every other agent** (Cursor, VS Code, Gemini CLI, Windsurf, Zed, Goose and more), documented in the
README and needing Node:

```
npx skills add einhornus/deja-drew-ai -g
npx add-mcp "<path to dejadrew> serve" --name dejadrew -g
```

plus a plain `mcpServers` JSON snippet for any other MCP client.

Done when each of the five agents, on a real install, passes the checks in "Testing".

## Phase 4: releases and docs

* **Versions.** `__version__` and the version in `plugin.json` must match, and `uv.lock` and the
  generated `SKILL.md` must be current. Add these checks to `build.ps1` and a GitHub Action.
* **Releases.** Tag every release. `install.*` installs the latest tag, not `main`. Claude Code reads
  `main`, and a version in `plugin.json` pins users until it changes, so bump it on every release.
* **Updating.** `claude plugin marketplace update deja-drew-ai`, then
  `claude plugin update dejadrew@deja-drew-ai`, or run the install script again.
* **README.** Lead with the install commands. Add three example prompts, a troubleshooting section,
  how to uninstall, and a privacy note: prompts and reference images go to OpenRouter under the
  user's key, and everything else stays on disk.
* Remove the PyPI steps from `build.ps1`, the README and `CLAUDE.md`.

## Testing

In every agent, in this order; only the last check costs money:

1. The server starts and lists its tools, from a clean download and again afterwards.
2. The skill triggers on "make a storyboard of ..." without naming DejaDrew.
3. `get_guide`, `create_project` and `preview_request` work, and the agent reads `prompting` before
   its first prompt and `quality` before its first score.
4. With a pre-seeded cache, a draw returns an image that the agent can describe correctly.
5. One real draw, scored through `check_quality`.

Run 1 on Windows, macOS and Linux in GitHub Actions. The rest is manual.

## What has been checked

Prototype on Windows 11, Claude Code 2.1.353, uv 0.14.0, against a scratch copy of the repo:

| Check | Result |
|---|---|
| `claude plugin validate` | Passes with warnings |
| `claude plugin install dejadrew --marketplace <path>` with no key | Installs; reports the key as unset |
| Server started with the plugin's `uv run` arguments by a test MCP client | 21 tools; `create_project` and `preview_request` work; relative paths resolve to the user's folder |
| First start, about 126 MB downloaded | 8.3 s on a fast connection |
| Later starts | 3.8 s |
| `uv tool install` from the GitHub zip | Works |
| Empty `OPENROUTER_API_KEY` with a `.env` present | Key not found: the bug fixed in phase 1 |

**Not checked:** the server started by Claude Code itself, installation from GitHub rather than a
local path, a real draw, macOS and Linux, and any agent other than Claude Code. Their rows come
from documentation.

## Risks

| Risk | Answer |
|---|---|
| uv is missing on the Claude Code route | Self-repair in the skill; the install script as the other route |
| Slow connection: the first start exceeds the client's limit (Claude Code's docs suggest raising it for servers that need over 30 s) | The script downloads everything beforehand. On the plugin route, the skill does it and asks for a reconnect. |
| Large dependencies (OpenCV, SciPy and scikit-image are about 93 MB of the download) | Accept for now. Replacing them could change normalization output, so it's a separate project. |
| The agent can't see returned images | The path is always returned. If an agent can't open images at all, list it as unsupported: scoring depends on it. |
| The agent skips a guide | Core rules load with the skill; reminders come with tool results; the server checks what it can; the comparison catches the rest |
| Prompt warnings are wrong (a character called Rose, an orange as a fruit) | They never block, and the text says to ignore them when they don't apply |
| Agents change their config formats | Prefer their own commands; print a snippet when unsure |

## Order

Phases 1 and 2 give a complete Claude Code plugin and can be released on their own. Phase 3 follows,
starting with whichever agent is available to test on. Phase 4's version check belongs with the
first release; the rest can come with phase 3.
