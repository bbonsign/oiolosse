{ inputs, ... }: {
  perSystem = { pkgs, ... }: {
    packages.nh = inputs.wrappers.lib.wrapPackage {
      inherit pkgs;
      package = pkgs.nh;
      env = {
        "NH_FLAKE" = "$HOME/oiolosse";
      };
      # nh's vendor completer takes the positional `spans` input, which Nushell
      # deprecated; replace it with one that reads the command from `place`.
      buildCommand.nushellCompleter = {
        after = [ "symlinkScript" ];
        data = ''
          completer="$out/share/nushell/vendor/autoload/nh.nu"
          if ! grep -q '{|spans|' "${pkgs.nh}/share/nushell/vendor/autoload/nh.nu"; then
            echo "nh's Nushell completer no longer uses {|spans|}; remove the workaround in modules/wrappers/nh.nix" >&2
            exit 1
          fi
          rm "$completer"
          cat > "$completer" <<'EOF'
          $env.config.completions.external.enable = true
          $env.config.completions.external.completer = do {
              let previous = $env.config.completions.external.completer?
              {|place|
                  if ($place.command | first) == "nh" {
                      COMPLETE=nu ^nh -- ...($place.command | skip 1) | from json
                  } else if $previous != null {
                      do $previous $place
                  }
              }
          }
          EOF
        '';
      };
    };
  };
}
