_: {
  flake.homeModules.nushell =
    { pkgs, ... }:
    {
      config = {
        programs.nushell = {
          enable = true;
          # Keep the pre-26.11 behavior. `true` would source home.sessionVariables
          # and home.sessionPath in env.nu, so nushell gets them even when it
          # starts without inheriting them from a login shell. Caveat: Home
          # Manager would then prepend a `source …` line to the generated env.nu.
          loadSessionVariables = false;
          plugins = [
            pkgs.nushellPlugins.gstat
            pkgs.nushellPlugins.query
            # pkgs.nushellPlugins.polars
          ];
          # remove the `ll` alias in favor os a nushell native ls alias in helpers.nu
          shellAliases = builtins.removeAttrs (
            (import ../_shellAliases.nix)
            // (import ../_shellAbbrs.nix)
            // {
              "h" = "help";
              ":h" = ":help";
              cleancontainers = "docker rm -v ...(docker ps -a -q -f status=exited | lines)";
              cleanimages = "docker rmi ...(docker images -q -f dangling=true | lines)";
              "ls2" = "ls */*"; # flat list of files at most one directory below pwd
            }
          ) [ "ll" ];
          envFile.source = ./env.nu;
          configFile.source = ./config.nu;
          loginFile = {
            text = ''
              $env.EDITOR = "nvim"
              $env.NIX_PATH = "nixpkgs=flake:nixpkgs"
            '';
          };
        };
      };
    };
}
