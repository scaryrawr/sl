# SL(1): Cure your bad habit of mistyping

SL (Steam Locomotive) runs across your terminal when you type "sl" as you meant to type "ls". It's just a joke command.

On terminals that support synchronized output, each animation redraw is presented as a complete frame.

Copyright 1993,1998,2014 Toyoda Masashi (<mtoyoda@acm.org>)

![Terminal Demo](cars.gif)

## Usage

```txt
Usage: sl [OPTIONS]

Options:
  -a, --accident  An accident is occurring. People cry for help. Lists all files
  -l, --logo      Little version
  -F, --fly       It flies like the galaxy express 999
  -c, --c51       C51 appears instead of D51
  -f, --files     Disables listing files and directories
  -h, --help      Print help
  -V, --version   Print version
```

### Piping

SL supports piping contents into it for printing things to the train car.

```sh
echo "Hello\nworld!" | sl
```

You can also pipe long/slow (only so slow though, if the train finishes before it gets a new line things are boring)
running processes into it:

```sh
# Print package names as they are built as train cars!
cargo build 2>&1 | awk -F' ' '/Compiling/ {print $2}' | sl
```

## Embed

You can embed the SL terminal in your own pages using query parameters:

```txt
https://scaryrawr.github.io/sl/embed.html?accident=true&fly=false&smoke=true&trainType=d51&messages=["hello","world"]
```

Supported query parameters:

- `accident`: true or false
- `fly`: true or false
- `smoke`: true or false
- `trainType`: d51, c51, or logo
- `messages`: URL encoded JSON array of messages

## Installation

### macOS and x64 Linux

Using [homebrew](https://brew.sh):

```sh
brew install scaryrawr/formulae/sl
```

### Fedora Linux

Using [copr](https://copr.fedorainfracloud.org/coprs/scaryrawr/sl/):

```sh
sudo dnf copr enable scaryrawr/sl
sudo dnf install sl
```

### Ubuntu and Debian-based Linux

Download the [latest release](https://github.com/scaryrawr/sl/releases/latest) `.deb` package and install:

```sh
# Automatically detect architecture
ARCH=$(dpkg --print-architecture)
sudo dpkg -i sl_*_${ARCH}.deb
```

### Windows

Download the [latest release](https://github.com/scaryrawr/sl/releases/latest) or using winget (winget may be a few
versions behind):

```pwsh
winget install scaryrawr.sl
# Override sl alias which was (Set-Location)
echo 'Set-Alias -Name sl -Value "C:\Program Files\sl\bin\sl.exe" -Force' >> $profile
Set-Alias -Name sl -Value "C:\Program Files\sl\bin\sl.exe" -Force
```

Using cargo:

```sh
cargo install --git https://github.com/scaryrawr/sl
```

## Development

With [Nix](https://nixos.org/download/) installed (including Determinate Nix), enter the locked development environment:

```sh
nix develop
bun install --frozen-lockfile
```

The flake provides Rust (including rustfmt, Clippy, rust-analyzer, sources, and the WASM target), Bun, Node.js 22,
wasm-pack, Zig 0.16, Git, GitHub CLI, and a C compiler. Linux also includes Firefox and geckodriver for WASM tests. It
supports Apple Silicon macOS and x86-64/ARM64 Linux; Windows developers can use WSL or a devcontainer. With upstream
Nix, enable `experimental-features = nix-command flakes` in your Nix configuration. For a single command without
entering a shell, use `nix develop --command bun run build`. Commit `flake.lock` updates when intentionally updating the
toolchain; keep Bun aligned with `packageManager`.

For native Rust alone, Nixpkgs' `cargo` and `rustc` are the simpler choice. SL uses
[rust-overlay](https://github.com/oxalica/rust-overlay) to include the matching `wasm32-unknown-unknown` standard
library in the same locked toolchain, so `wasm-pack` and native Cargo builds work without a separate
`rustup target add`.

The [Fedora devcontainer](.devcontainer/README.md) installs the same tools from the flake and includes native RPM build
tools. The lint and website CI jobs also use `nix develop`. Native release builders retain their platform toolchains so
packages do not depend on `/nix/store`.

### Without Nix

Use Bun 1.4.4 (the pinned version) for the built-in formatter. Run `bun run format` to format files and `bun run lint`
for Oxlint, including type-aware and React Hooks checks.

Install the JavaScript dependencies and WebAssembly build tools before building the website:

```sh
bun install
bun run setup
```

`bun run setup` installs the Rust `wasm32-unknown-unknown` target through rustup and installs `wasm-pack` when missing.
Inside the Nix environment these tools are already supplied, so setup only checks them. The build and dev scripts also
check for these prerequisites and print the setup command if anything is missing.

`bun run build` generates the home page's documentation and train links as HTML in `apps/page/lib/`. Only the demo
controls and live terminals need browser JavaScript. `bun run dev` regenerates the HTML when its source changes.

### CI builds

GitHub Actions uses five build jobs. One Ubuntu runner builds both amd64 and arm64 Debian packages and runs the native
Linux debug and release smoke checks. One Windows runner builds both x64 and ARM64 MSVC binaries and NSIS installers.
The ARM64 binaries are cross-compiled, not executed. A separate Ubuntu job cross-compiles debug and release macOS
binaries for Intel and Apple Silicon without runtime checks. Other jobs handle Fedora RPM validation and the website
build. Pages deployment and tagged releases use additional jobs when their conditions match. Tagged releases require the
Fedora, Ubuntu, and Windows builds, but do not wait for the macOS cross-build.
