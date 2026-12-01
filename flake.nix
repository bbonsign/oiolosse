{
  description = "My NixOS configuration";

  nixConfig = {
    extra-substituters = [ "https://noctalia.cachix.org" ];
    extra-trusted-public-keys = [
      "noctalia.cachix.org-1:pCOR47nnMEo5thcxNDtzWpOxNFQsBRglJzxWPp3dkU4="
    ];
  };

  # Inputs are pinned with tack: edit .tack/pins.toml or use `tack add/update`.
  outputs =
    { self, ... }@args:
    let
      # flake-parts reads `self.inputs` for `inputs'`, so expose the tack pins there too.
      inputs = (import ./.tack) { overrides = args.tackOverrides or { }; } // {
        self = self // {
          inherit inputs;
        };
      };
    in
    inputs.flake-parts.lib.mkFlake { inherit inputs; } (inputs.import-tree ./modules);
}
