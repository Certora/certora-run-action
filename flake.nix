{
  description = "Certora Run Action";

  inputs = {
    nixpkgs.url = "github:nixos/nixpkgs";
    flake-utils.url = "github:numtide/flake-utils";
    flake-compat = {
      url = "github:edolstra/flake-compat";
      flake = false;
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      flake-utils,
      flake-compat,
      ...
    }:
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        pkgs = import nixpkgs {
          inherit system;
          overlays = [ ];
        };

        devShell =
          with pkgs;
          mkShellNoCC {
            name = "certora-run-action-env";
            packages = [
              python314
              uv
              jq
              gh
            ];

            nativeBuildInputs = [
              # set SOURCE_DATE_EPOCH so we can use python wheels
              ensureNewerSourcesForZipFilesHook
            ];

            shellHook = ''
              unset PYTHONPATH
            '';
          };
      in
      {
        devShell = devShell;
        packages = {
          dev-shell = devShell.inputDerivation;
        };
      }
    );
}
