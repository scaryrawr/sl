# Development Container Configurations

This repository provides a default Ubuntu development container and a Fedora container used for RPM builds. Both use
`ghcr.io/devcontainers/features/nix:1` and the repository's locked flake for the development toolchain. The feature
installs upstream Nix; local Determinate Nix installations use the same flake with `nix develop`.

## Available Configurations

### Ubuntu (Default)

- **Configuration**: `.devcontainer/devcontainer.json`
- **Base Image**: `mcr.microsoft.com/devcontainers/base:noble`
- **Features**: Common Utils, Nix, and Rex
- **Setup**: `.devcontainer/onCreateCommand.sh` installs `.#dev-tools` into the user's Nix profile, installs JavaScript
  dependencies, and checks the WASM prerequisites

### Fedora (RPM Builds)

- **Configuration**: `.devcontainer/fedora/devcontainer.json`
- **Base Image**: `fedora:latest`
- **Features**: Common Utils (with vscode user) and Nix
- **Setup**: Installs native RPM tools, then runs the shared Nix setup
- **Additional Packages**: dnf-plugins-core, cargo, C development tools, RPM development tools, rpkg
- **CI**: `.github/workflows/fedora-build.yml` uses this configuration to build the RPM with `rpkg` and smoke-test the
  packaged binary. That job uses Fedora's native toolchain to avoid linking the RPM against `/nix/store`

## Usage

Use **Dev Containers: Reopen in Container** in VS Code for the default Ubuntu environment. For RPM packaging work,
select the Fedora configuration.

Rust (including the WASM target, rustfmt, Clippy, rust-analyzer, and sources), Bun, Node.js 22, wasm-pack, Zig 0.16,
Git, GitHub CLI, a C compiler, Firefox, and geckodriver come from `flake.lock`, not separate language features. Rex
remains an Ubuntu feature because it supplies terminal integration rather than the project build toolchain. After
changing the flake or lock file, rebuild the container to refresh its profile.

For manual RPM builds, use Fedora's toolchain:

```sh
env PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin rpkg install --outdir ~/rpkg-build
```

## VSCode Extensions

Both configurations include the following VS Code extensions:

- GitHub Actions
- Rust Analyzer
- Dependi
- CodeLLDB

## Environment

Both configurations prepend `/home/vscode/.nix-profile/bin` to the remote user's `PATH`, so tools are available to
terminals, VS Code extensions, and lifecycle commands without manually entering `nix develop`. Cargo uses its default
`$HOME/.cargo` directory; Rust itself and the WASM target are managed by Nix, not rustup.

The flake is installed at container creation rather than through the feature's `flakeUri` option, because the local
workspace is not available during the feature's image-build step. The feature starts the Nix daemon without requiring
systemd, including on Fedora.
