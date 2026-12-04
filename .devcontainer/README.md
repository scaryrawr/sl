# Development Container Configurations

This repository provides a default Ubuntu development container and a Fedora container used for RPM builds.

## Available Configurations

### Ubuntu (Default)

- **Configuration**: `.devcontainer/devcontainer.json`
- **Base Image**: `mcr.microsoft.com/devcontainers/base:noble`
- **Features**: Common Utils, Rust, Node.js, GitHub CLI, Bun, Rex, and Zig
- **Setup**: `.devcontainer/onCreateCommand.sh` selects stable Rust and runs `bun run setup`

### Fedora (RPM Builds)

- **Configuration**: `.devcontainer/fedora/devcontainer.json`
- **Base Image**: `fedora:latest`
- **Features**: Common Utils (with vscode user), Rust, Node.js, Zig, and Bun
- **Additional Packages**: dnf-plugins-core, cargo, C development tools, RPM development tools, rpkg, gh
- **CI**: `.github/workflows/fedora-build.yml` uses this configuration to build the RPM with `rpkg` and smoke-test the
  packaged binary

## Usage

Use **Dev Containers: Reopen in Container** in VS Code for the default Ubuntu environment. For RPM packaging work,
select the Fedora configuration.

## VSCode Extensions

Both configurations include the following VS Code extensions:

- GitHub Actions
- Rust Analyzer
- Dependi
- CodeLLDB

## Environment Variables

Both configurations set:

- `CARGO_HOME=/home/vscode/.cargo` - Custom cargo home directory
