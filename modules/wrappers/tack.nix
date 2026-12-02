{ inputs, ... }:
{
  perSystem =
    { pkgs, ... }:
    {
      packages.tack = inputs.wrappers.lib.wrapPackage {
        inherit pkgs;
        package = pkgs.tack;
        # Like nh, tack's vendor completer still takes the deprecated positional
        # input. Adapt both its command access and fallback to the place record.
        buildCommand.nushellCompleter = {
          after = [ "symlinkScript" ];
          data = ''
            completer="$out/share/nushell/vendor/autoload/tack.nu"
            rm "$completer"
            cp "${pkgs.tack}/share/nushell/vendor/autoload/tack.nu" "$completer"
            chmod u+w "$completer"
            substituteInPlace "$completer" \
              --replace-fail '{|spans|' '{|place|' \
              --replace-fail '$spans |' '$place.command |' \
              --replace-fail 'do $previous $spans' 'do $previous $place'
          '';
        };
      };
    };
}
