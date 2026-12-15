_: {
  flake.homeModules.neovim =
    { pkgs, ... }:
    {
      config = {
        programs.neovim = {
          sideloadInitLua = true;
          enable = true;
          defaultEditor = true;
          viAlias = true;
          vimAlias = true;
          withNodeJs = true;
          withPython3 = true;
          withRuby = false;
          extraPackages = [
            pkgs.gcc
            pkgs.lua-language-server
          ];
        };
      };
    };
}
