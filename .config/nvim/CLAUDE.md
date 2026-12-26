# CLAUDE.md

Personal Neovim (0.12+) config using **lazy.nvim**. Namespace: `o9n`.

## Load Order
```
init.lua → o9n.core (option → keymap → autocmd) → o9n.lazy (imports plugin/, plugin/lsp, plugin/dap)
```
`mapleader` is `\` and is set in `core/option.lua` before lazy.nvim loads.

## Convention
Plugin specs: prefer `opts`/`keys` over a `config` function, and keep helpers `local`.

## Key Mappings
| Key | Action |
|-----|--------|
| `<leader>ff` / `fs` / `fr` / `fb` / `fc` | Files / grep / recent / buffers / grep word |
| `<leader>ee` / `ef` | Explorer toggle / reveal file |
| `<leader>lg` | Lazygit |
| `gd` `gR` `gi` `gt` `gI` | Definition / references / impl / type def / TS source def |
| `gr` `K` `<leader>ca` | Rename / hover / code action |
| `gp` | Peek definition in a float (q/Esc closes) |
| `gh` | All LSP locations (defs, refs, impls, types) in a Trouble popup (Esc closes) |
| `[e` `]e` `[E` `]E` | Diagnostics / errors |
| `<leader>sl` `sb` `sw` | Line / buffer / workspace diagnostics |
| `]h` `[h` `<leader>h*` | Git hunks (gitsigns) |
| `<leader>x*` | Trouble |
| `<leader>mp` | Format |
| `ss` / `sv`, `sh/sj/sk/sl` | Split / navigate windows |
| `<leader>sm` | Zoom split |
| `<F6>` | Floating terminal |
| `<C-/>` | Toggle comment |

## Formatting
Lua: `stylua lua after` (2 spaces, see `.stylua.toml`).
