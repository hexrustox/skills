{
  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs?ref=nixos-unstable";
    nix-capsule.url = "github:hexrustox/nix-capsule?ref=v0.11.1";
  };

  outputs =
    { ... }@inputs:
    let
      system = "x86_64-linux";
      pkgs = import inputs.nixpkgs {
        inherit system;
        overlays = [
          inputs.nix-capsule.overlays.default
        ];
      };
      capsule-lib = inputs.nix-capsule.lib { inherit pkgs; };
    in
    {
      devShells.${system} = {
        default = capsule-lib.mkShell {
          image = "ubuntu:latest";
          extraOptions = [
            "-e"
            "NIX_PATH"
            "-v"
            "xdg_bin:/root/.local/bin"
            "-v"
            "uv_data:/root/.local/share/uv"
            "-v"
            "opencode_data:/root/.local/share/opencode"
          ];
          wrappers = [
            "description-trigger"

            "nixd"
            "skills"
            "uv"
          ];
        };
        container = pkgs.mkShellNoCC {
          packages = with pkgs; [
            git
            nixd
            nixfmt
            skills
            uv

            opencode
          ];
          shellHook = ''
            export PATH="$HOME/.local/bin:$PATH"
            export SSL_CERT_FILE="${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
          '';
        };
      };

    };

}
