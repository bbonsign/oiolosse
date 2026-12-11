-- https://www.lazyvim.org/configuration/recipes#change-surround-mappings
require("mini.surround").setup({
  mappings = {
    add = "s", -- Add surrounding in Normal and Visual modes
    delete = "ds", -- Delete surrounding
    find = "sf", -- Find surrounding (to the right)
    find_left = "sF", -- Find surrounding (to the left)
    highlight = "sh", -- Highlight surrounding
    replace = "cs", -- Replace surrounding
    update_n_lines = "sn", -- Update `n_lines`

    suffix_last = "l", -- Suffix to search with "prev" method
    suffix_next = "n", -- Suffix to search with "next" method
  },
  custom_surroundings = {
    -- Markdown code block with fences on their own lines, e.g. `sipc` then
    -- type a language (or nothing). Use linewise motions/selections.
    c = {
      output = function()
        local lang = MiniSurround.user_input("Language") or ""
        return { left = "```" .. lang .. "\n", right = "\n```" }
      end,
      -- Any info string (`c++`, `sh title="x"`), indented or trailing-space fences
      input = { "[ \t]*```[^\n]*\n().-()\n[ \t]*```[ \t]*" },
    },
  },
})

-- Native fallback: wrap the selected lines in a code block, prompting for a
-- language. <Esc> at the prompt cancels.
vim.keymap.set("x", "<leader>`", function()
  vim.cmd("normal! \27") -- leave visual mode so '< and '> are set
  local s, e = vim.fn.line("'<"), vim.fn.line("'>")
  local lang = vim.fn.input({ prompt = "Language: ", cancelreturn = vim.NIL })
  if lang == vim.NIL then
    return
  end
  vim.fn.append(e, "```")
  vim.fn.append(s - 1, "```" .. lang)
end, { desc = "Wrap lines in code block" })
