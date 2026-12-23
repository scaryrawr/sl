{
  description = "SL development environment";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    rust-overlay = {
      url = "github:oxalica/rust-overlay";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs =
    { nixpkgs, rust-overlay, ... }:
    let
      systems = [
        "aarch64-darwin"
        "aarch64-linux"
        "x86_64-linux"
      ];
      forEachSystem = nixpkgs.lib.genAttrs systems;
      environment =
        system:
        let
          pkgs = import nixpkgs {
            inherit system;
            overlays = [ rust-overlay.overlays.default ];
          };
          rust = pkgs.rust-bin.stable.latest.default.override {
            extensions = [
              "rust-src"
              "rust-analyzer"
            ];
          };
          blood =
            let
              host =
                if system == "aarch64-darwin" then
                  "macos-arm64"
                else if system == "aarch64-linux" then
                  "linux-arm64"
                else
                  "linux-x86_64";
              hash =
                if system == "aarch64-darwin" then
                  "sha256-fLtV2uWdciTi0fscaiBKTTYBBcJY96ig5GNjfO2SISg="
                else if system == "aarch64-linux" then
                  "sha256-JI0XnE1CwjigWrhQi13iye4yeCKQUyJ06AVjk+RtHpA="
                else
                  "sha256-HtnBoi8mpd4EkBoM0qxOXchvx03BFRIx0wzAH4ihucg=";
            in
            pkgs.stdenvNoCC.mkDerivation {
              pname = "blood";
              version = "0.0.19";
              src = pkgs.fetchurl {
                url = "https://github.com/anomalyco/blood/releases/download/v0.0.19/blood-0.0.19-${host}.tar.gz";
                inherit hash;
              };
              dontConfigure = true;
              dontBuild = true;
              dontUnpack = true;
              nativeBuildInputs = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
                pkgs.autoPatchelfHook
              ];
              buildInputs = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
                pkgs.stdenv.cc.cc.lib
              ];
              installPhase = ''
                mkdir -p source $out/bin
                tar -xzf $src -C source
                cp source/blood $out/blood-real
                cp -R source/std-store $out/std-store
                cat > $out/bin/blood <<EOF
                #!${pkgs.runtimeShell}
                export BLOOD_STD_STORE="$out/std-store"
                exec "$out/blood-real" "\$@"
                EOF
                chmod +x $out/bin/blood
              '';
            };
          tools = [
            rust
            blood
            pkgs.llvmPackages.clang
            pkgs.llvmPackages.lld
            pkgs.bun
            pkgs.nodejs_22
            pkgs.zig_0_16
            pkgs.git
            pkgs.gh
            pkgs.pkg-config
            pkgs.stdenv.cc
          ];
        in
        assert pkgs.lib.assertMsg (
          (builtins.fromJSON (builtins.readFile ./package.json)).packageManager == "bun@${pkgs.bun.version}"
        ) "Update the Nix Bun version and packageManager together.";
        {
          shell = pkgs.mkShell { packages = tools; };
          profile = pkgs.buildEnv {
            name = "sl-dev-tools";
            paths = tools;
          };
        };
    in
    {
      devShells = forEachSystem (system: {
        default = (environment system).shell;
      });
      packages = forEachSystem (system: {
        dev-tools = (environment system).profile;
      });
    };
}
