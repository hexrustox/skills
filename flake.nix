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
            "-v"
            "skills-xdg-bin:/root/.local/bin"
            "-v"
            "skills-uv-data:/root/.local/share/uv"
            "-v"
            "skills-opencode-data:/root/.local/share/opencode"
            "-v"
            "/tmp/skill-description-trigger:/tmp/skill-description-trigger"
            "-v"
            "/tmp/output-eval:/tmp/output-eval"
            "-v"
            "/tmp/project-skills:/tmp/project-skills"
          ];
          wrappers = [
            "description-trigger"
            "output-eval"
            "package-skill"
            "uv"
          ];
          preShellHook = ''
            mkdir -p /tmp/skill-description-trigger /tmp/output-eval /tmp/project-skills
            export TEMP=/tmp/project-skills
            export TEMPDIR=/tmp/project-skills
          '';
        };
        container = pkgs.mkShellNoCC {
          packages = with pkgs; [
            git
            opencode
            skills
            uv
          ];
          shellHook = ''
            export PATH="$HOME/.local/bin:$PATH"
            export SSL_CERT_FILE="${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
            export TEMP=/tmp/project-skills
            export TEMPDIR=/tmp/project-skills
          '';
        };
      };

    };

}
