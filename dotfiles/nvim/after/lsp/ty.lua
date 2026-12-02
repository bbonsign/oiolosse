return {
  -- Prefer the project's own ty so the server matches the version it pins;
  -- otherwise fall back to `ty` on PATH (Mason's).
  cmd = function(dispatchers, config)
    local root = config.root_dir
    local exe = "ty"
    if root then
      -- x8-lambda keeps one .venv per workspace, above each Lambda's root.
      local workspace = root:match("^(.-/x8%-lambda%.repo/[^/]+)")
      for _, dir in ipairs({ root, workspace }) do
        if vim.fn.executable(dir .. "/.venv/bin/ty") == 1 then
          exe = dir .. "/.venv/bin/ty"
          break
        end
      end
    end
    return vim.lsp.rpc.start({ exe, "server" }, dispatchers, {
      cwd = root,
      env = config.cmd_env,
    })
  end,
}
