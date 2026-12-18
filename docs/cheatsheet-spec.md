# Spec: Terminal Command Cheatsheet for the Sway Rice

Owner: Max (alexx-codes). Repo: fedora-sway-rice. Machine: Fedora 44 ThinkPad X1 Carbon, Sway, Foot, SDDM.
Status: decisions below are LOCKED from an interview with Max. Do not re-open them. If something is
genuinely unclear, ask Max one short question; otherwise follow the spec.

---

## 1. Goal

A read-only command cheatsheet Max can pop open with a keybind and search instantly, to build muscle memory
for commands and syntax he uses on the job and in labs. It must be fast, readable, and match the rice theme.

Max's learning goal is part of the spec: he wants to **understand how it works and make his own changes**,
including learning SQL by editing his own data. Explain what you build in plain language as you go.

---

## 2. Locked decisions

| Area | Decision |
|---|---|
| Open | Keybind **Mod+/** opens a floating **Foot** terminal running the cheatsheet |
| Search UI | **fzf** (fuzzy finder) |
| Flow | **Pick the tool first, then search inside that tool** (two steps, fzf both times) |
| Behavior on select | **Read-only. Display only.** No clipboard copy, no run-on-select |
| Entry layout | **Slim list + preview pane** (details below) |
| Stack | **Shell script + SQLite + fzf.** No Python (or any interpreter) at open time |
| v1 tools | **Splunk (SPL), Docker, Linux commands + troubleshooting** |
| Later (not v1) | Red team / security tools (nmap, etc.). Design so adding a tool needs no schema change |
| Authoring | Claude Code drafts entries; Max verifies and adds notes from real use |
| Starter set size | **Not decided. Decided after the research gate (Phase 1)** |
| Practice features | **None in v1** (no quiz, no command of the day). Lookup only |

Explicitly OUT of scope for v1: clipboard, running commands, quiz mode, progress tracking, red team tools,
any daemon, autostart entry, or systemd service.

---

## 3. Phases (follow in order, stop at the gates)

### Phase 0: Read the repo first
- Read the existing repo conventions before writing anything: per-tool top-level config folders
  (`sway/`, `waybar/`, `quickshell/`, `matugen/`), shared `shared/` folder, **verb-first scripts, flat in `scripts/`**,
  dark/light toggle via pre-baked palettes with a symlink swap.
- Architecture note: Sway and friends read a **deployed copy at `~/.config/rice/`**, synced with
  `./install.sh --configs-only`. Anything new must work through that same path.
- Work on a new git branch. Touch only files this feature needs.
- Check `fzf` and `sqlite3` are installed. If not, **tell Max the exact `dnf install` command and wait**; do not assume sudo.

### Phase 1: Research gate (STOP after this phase and show Max)
Goal: decide what belongs in the starter set, ranked by how much Max will actually use it.

Sources:
1. **Max's own shell history.** Find his history file (check `$SHELL`, `$HISTFILE`, `~/.bash_history`, zsh/fish equivalents).
   Count frequency of command names and subcommands (e.g. `docker logs`, `systemctl status`, `journalctl`).
   **Privacy rules:** report counts and command names only. Never print full history lines, never copy anything that
   looks like a token, password, key, or URL with credentials into any file or output. Keep all analysis local.
2. **Official docs**, via web search/fetch: Splunk SPL search reference and quick reference, Docker CLI reference,
   Linux/systemd/networking essentials (man pages, Fedora docs, systemd docs).
3. Max's context for relevance: he is a cloud security engineering student, runs a Splunk lab and Docker containers
   (Juice Shop + Splunk), Proxmox, and Linux (Fedora, CachyOS, Kali), and troubleshoots end-user workstations on the job.

Deliverable of Phase 1: a ranked candidate list per tool, grouped into priority tiers, plus a **proposed entry count
per tool with reasoning**. Then **stop and wait for Max's approval or edits.** Do not write entries yet.

Priority tiers:
- 1 = core (used daily/weekly)
- 2 = common (used monthly or in specific situations)
- 3 = reference (rarely, but painful to look up)

### Phase 2: Prove the pipeline with a tiny version
Build the full path end to end with about 5 entries in one tool, so Max can see it work before the content is filled in.
- Schema, build script, launcher script, Sway keybind, floating window rule, theme.
- Verify (Section 7) before moving on.

### Phase 3: Fill the content
- Draft the approved entries per Section 6 standards.
- **Verify every entry**: Linux and Docker commands against `--help` / `man` on this machine where installed;
  Splunk against official Splunk docs. Record the verification source in the entry's `source` field.
  If a command cannot be verified, mark it clearly and tell Max. Do not guess flags.

### Phase 4: Teach and hand over
- Add `docs/cheatsheet-sql-guide.md` (see Section 8).
- Run Max's existing `code-reviewer` subagent on the diff.
- Give Max a short plain-language walkthrough: how the pieces fit, where to edit, how to add an entry.

---

## 4. Architecture

```
Mod+/  (sway bindsym)
  -> foot --app-id cheatsheet  (floating, centered, themed)
      -> scripts/open-cheatsheet   (shell, sub-100ms to interactive)
           step 1: fzf over tool names           (SELECT DISTINCT tool ...)
           step 2: fzf over entries of that tool (list line + preview pane)
```

- **SQLite** stores the data. **fzf** does all fuzzy matching. SQLite does not need full-text search (FTS5) at this scale; do not add it.
- **Source of truth = plain-text SQL seed files in git** (one per tool, e.g. `cheatsheet/seed/docker.sql`), because binary `.db` files diff badly.
  The `.db` is a **built artifact** (gitignored), produced by an idempotent build script (e.g. `scripts/build-cheatsheet-db`)
  and placed where the rice's deploy convention says (likely under `~/.config/rice/`). Rebuilding from seed must always give the same DB.
- Adding a tool later = adding a seed file. No schema change.
- Script names are **verb-first**, flat in `scripts/`. Follow the repo's existing naming and style exactly.

### Suggested schema (adjust if you find a better fit, but keep it simple and explain changes)
```
entries(
  id          INTEGER PRIMARY KEY,
  tool        TEXT NOT NULL,        -- 'docker', 'splunk', 'linux', ...
  category    TEXT,                 -- e.g. 'logs', 'networking', 'stats'
  command     TEXT NOT NULL,        -- exact syntax, <placeholders> in angle brackets
  summary     TEXT NOT NULL,        -- one line, what it does
  when_to_use TEXT NOT NULL,        -- one concrete situation
  flags       TEXT,                 -- breakdown, ONLY when flags are non-obvious
  gotcha      TEXT,                 -- ONLY when a real trap exists
  priority    INTEGER NOT NULL DEFAULT 2,  -- 1 core, 2 common, 3 reference
  source      TEXT                  -- how it was verified (man page, doc URL)
)
```
Leave room to add a `progress` table later (known/unknown tracking) without touching `entries`.

---

## 5. UI behavior

- **Step 1, tool picker:** fzf list of tools. Enter selects.
- **Step 2, entry search:** list lines look like `command   summary`, **sorted by priority first** (a marker like a star for priority 1).
  Typing fuzzy-filters instantly. The **preview pane** (to the side or bottom, toggleable) shows `when_to_use`, `flags`, `gotcha`, `source`.
- **Keys:** Esc quits. One key returns to the tool picker (e.g. Ctrl-B, choose and document it). Enter in step 2 just stays on the entry (read-only); do not exit or run anything.
- **Readability matters:** wrap long preview text, consistent column alignment, no wall of text.
- **Theme:** fzf colors must come from the **active rice palette** (Tokyo Night dark default, pastel light via the existing symlink-swap toggle), read from the same palette files, not hardcoded. Toggling light/dark must be reflected next time it opens.
- **Window:** Foot with `--app-id cheatsheet`, plus a Sway `for_window [app_id="cheatsheet"]` rule: floating, centered, sensible size. Verify the Foot flag name against the installed version.

---

## 6. Entry writing standards (Phase 3)

- `command`: exact, copy-correct syntax. Use `<placeholders>` for variable parts.
- `summary`: one line, plain language, about 70 characters or less.
- `when_to_use`: one concrete real situation (example: "Container exited and you need to see why"), not a restatement of the summary.
- `flags`: only for non-obvious flags; each flag on its own line with a plain meaning.
- `gotcha`: only if a real, common mistake exists. Do not invent filler.
- Do not pad. A short accurate entry beats a long one. The goal is fast recall, not a manual.
- Do not include dangerous commands without a gotcha stating the danger (example: `docker system prune -a`, `rm -rf`, `chmod -R`).
- Max works in Splunk SPL, Docker, and Linux troubleshooting. Prefer entries that match troubleshooting and lab workflows over trivia.

---

## 7. Keybind and Sway integration (check before writing)

- **Before adding the bind**, search the live config and every included/deployed file (repo `sway/`, `~/.config/rice/`, any `include`)
  for existing bindings, especially anything on `$mod+slash` (keysym is `slash`). Confirm how `$mod` is defined in this rice.
- **If there is a conflict, do not overwrite it.** Report it to Max and propose an alternative.
- Do **not** add autostart entries, systemd units, or background processes. A previous Sway session of Max's broke from autostart/systemd failures.
  This feature needs no daemon.
- After wiring: `swaymsg reload` (or the repo's documented path) must succeed with no errors, and the rest of the session must be unaffected.

### Acceptance checks (all must pass before calling it done)
1. Mod+/ opens a centered floating window and Esc closes it, with no side effects.
2. Tool picker shows exactly the v1 tools; selecting one shows only that tool's entries.
3. Typing `logs` inside Docker surfaces `docker logs` near the top. Preview pane shows the detail fields.
4. Toggling dark/light changes the cheatsheet colors the next time it opens.
5. `time` on the launcher script (excluding terminal startup) is imperceptible; report the number. **No Python at open time.**
6. Rebuilding the DB from seed files is idempotent and gives the same result.
7. Works after `./install.sh --configs-only` on a clean sync.
8. No existing keybind or session behavior changed.

---

## 8. Security and correctness rules for the scripts

Max is studying security. Build these habits in, and point them out as teaching moments:
- **SQL injection:** never paste user input or entry text into a SQL string. In the `sqlite3` CLI use `.parameter set @id <value>` and
  reference `@id` in the query. Only integer ids from the database should be passed through fzf placeholders.
- **Shell injection:** fzf placeholders like `{1}` are substituted into shell commands for previews. Pass only the numeric `id` column that way,
  quote it, and validate that it is an integer. Never interpolate `command`, `summary`, or any free-text field into a shell command.
- Quote all variables, use `set -euo pipefail`, handle a missing DB with a clear message that says how to rebuild it.
- Run `shellcheck` on every script if available.

---

## 9. Teaching deliverable: `docs/cheatsheet-sql-guide.md`

Max is a first-year CS student and wants to learn SQL by changing his own data. Write a short guide that:
- Explains the schema in plain language and the seed-file workflow (edit text, rebuild DB).
- Gives 8 to 10 starter queries on his data, each with a one-line explanation: `SELECT` with `WHERE`, `ORDER BY`, `COUNT` with `GROUP BY` (entries per tool),
  `LIKE`, `INSERT` (adding an entry), `UPDATE`, `DELETE`, and one parameterized query.
- Gives Max **one exercise**: he writes his own `INSERT` for a command he used this week and rebuilds. Do not write it for him; give the hint and check his work.
- Mentions in two sentences why the `progress` table is the natural next SQL project.

---

## 10. Working style for this session

- Max writes casually with typos; read for intent. Keep explanations direct and short, define new terms the first time, and explain the why.
- When you finish a phase, summarize in a few lines: what changed, what to test, what is next.
- Be honest about anything you could not verify. Do not present unverified commands as correct.
