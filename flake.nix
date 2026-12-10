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
            targets = [ "wasm32-unknown-unknown" ];
          };
          tools = [
            rust
            pkgs.bun
            pkgs.nodejs_22
            pkgs.wasm-pack
            pkgs.zig_0_16
            pkgs.git
            pkgs.gh
            pkgs.pkg-config
            pkgs.stdenv.cc
          ]
          ++ pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
            pkgs.firefox
            pkgs.geckodriver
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
