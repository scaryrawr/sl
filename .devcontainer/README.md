# Fedora Development Container

This repository uses one Fedora development container for development and RPM builds. It uses
`ghcr.io/devcontainers/features/nix:1` and the repository's locked flake for the development toolchain. The feature
installs upstream Nix; local Determinate Nix installations use the same flake with `nix develop`.

## Configuration

- **Configuration**: `.devcontainer/devcontainer.json`
- **Base Image**: `ghcr.io/scaryrawr/fedora-base:45` (x86-64 and ARM64, with the `vscode` user)
- **Features**: Common Utils, Nix, SSH server, and Rex
- **Image build**: `.devcontainer/Dockerfile` installs native RPM tools and copies the flake, lock file, and
  `package.json` into `/opt/sl-toolchain`. The Nix feature installs `.#dev-tools` from that copy into its system profile
- **Workspace setup**: `postCreateCommand` trusts the bind-mounted checkout for Git and runs
  `bun install --frozen-lockfile`. No setup script is needed: the flake already supplies Blood and LLVM/lld
- **Additional Packages**: dnf-plugins-core, cargo, Clang/lld, C development tools, RPM development tools, rpkg
- **CI**: `.github/workflows/fedora-build.yml` uses this configuration to build the RPM with `rpkg` and smoke-test the
  packaged binary. That job uses Fedora's native toolchain to avoid linking the RPM against `/nix/store`

`sl.spec` includes both pinned Linux Blood archives in the source RPM so Copr can rebuild it on x86-64 or ARM64 without
Nix. The build verifies the selected archive's checksum and uses Fedora's Clang/lld. The devcontainer runs that same
spec, but is not a substitute for testing a clean Copr/mock buildroot.

## Usage

Use **Dev Containers: Reopen in Container** in VS Code. The same configuration supports normal development and RPM
packaging; no separate container is needed.

Rust (including rustfmt, Clippy, rust-analyzer, and sources), Bun, Node.js 22, Blood 0.0.19, LLVM/lld, Zig 0.16, Git,
GitHub CLI, and a C compiler come from `flake.lock`, not separate language features. Rex and the SSH server supply
terminal integration rather than the project build toolchain. After changing the flake or lock file or `package.json`,
rebuild the container to refresh its toolchain.

For manual RPM builds, use Fedora's toolchain:

```sh
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
unset BLOOD BLOOD_CC BLOOD_AR BLOOD_STD_STORE
mkdir -p ~/rpkg-build
rpkg spec --outdir ~/rpkg-build
spectool -g -C ~/rpkg-build ~/rpkg-build/sl.spec
rpkg install --outdir ~/rpkg-build
```

## VSCode Extensions

The container includes the following VS Code extensions:

- GitHub Actions
- Rust Analyzer
- Dependi
- CodeLLDB

## Environment

The Nix feature adds its system profile to `PATH`, so tools are available to terminals, VS Code extensions, and
lifecycle commands without manually entering `nix develop` or installing a per-user profile. Cargo uses its default
`$HOME/.cargo` directory; Rust itself is managed by Nix, not rustup.

The feature's `flakeUri` points at `path:/opt/sl-toolchain#dev-tools`, so the toolchain is installed and cached during
the image build without depending on a mounted workspace. The feature starts the Nix daemon without requiring systemd,
including on Fedora. `.dockerignore` keeps Git metadata, dependencies, and generated build output out of the
repository-root build context.
