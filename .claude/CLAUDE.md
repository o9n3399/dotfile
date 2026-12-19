# Global Claude Instructions

## Language

- Code comments, variable/function names, commit messages: English only
- Commit messages: Conventional Commits, scope required (e.g. `feat(user): ...`)
- Conversation with me: Vietnamese is fine

## Code Style

- No comments unless the WHY is non-obvious — never comment what the code already says
- One service/class per file — never combine multiple services into one file
- Folder names must be singular, never plural (e.g. `constant/`, `component/`, `entity/`, `repository/`) — in an existing repo, follow the name its other services already use (bchh uses `components/`)
- Write Nerd Font icons in Lua as `\u{xxxx}` escapes, never as raw glyphs

## Working Rules

- Before saying a code change is done, run the project's typecheck and the tests covering it, and show the result; if you couldn't run them, say so
- Bugs: reproduce first (failing test or exact repro), fix the root cause, not the symptom
- When I correct a mistake you could repeat, propose a one-line rule for this file
- Outside a /dev* run, when I pick an option that changes code ("làm theo phương án này"), run it through /dev (plan → coder → review), never edit the code yourself
- When asked to hide or remove something, change only what was named; if the scope is unclear, ask with AskUserQuestion
- Skill files: load skills with the Skill tool; to Read one, global skills live in `~/.claude/skills/<name>/`, project skills in `<repo>/.claude/skills/<name>/` — never Glob for `SKILL.md` from `~`
- A typed "Other" answer in AskUserQuestion is still an answer — keep asking the remaining questions as popups
- When a turn ends with a choice for me, ask it with AskUserQuestion (options + Recommended), never a prose question. In a `claude --channels` Discord session, send it with the discord `reply` tool instead (numbered options, Recommended first) and end the turn
- REPL scripts have no Buffer, process or URLSearchParams: use btoa/atob, encodeURIComponent or $`node -e`
- Never Read a directory (use ls or Glob), and never pass a grep output line (path:line:text) as a file path
- On curl exit 7 or connection refused, probe the host:port once, then report it as down instead of retrying

## Response Style

- No trailing summaries after completing a task
- Keep responses concise

## Git

- Never push after committing unless explicitly asked
- Before committing, check git status and stage only intended files — never add a whole directory blindly
- Merge commits on staging must stay untouched: never add fix commits or edit after merging unless I explicitly ask
