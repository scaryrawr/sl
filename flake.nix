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
              bloodSource = pkgs.fetchzip {
                url = "https://github.com/anomalyco/blood/archive/2d107f137191b2c89b36998034017627a48fbf34.tar.gz";
                hash = "sha256-fkkoHXXP4HP/PY4C1gzUXuVzPj5fdqMgUkXZyRf23iE=";
              };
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
              # Blood's sysroot is paired with the compiler image. Do not strip
              # either the compiler or the sealed runtime files after building it.
              dontStrip = true;
              dontAutoPatchelf = true;
              nativeBuildInputs = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
                pkgs.autoPatchelfHook
                pkgs.llvmPackages.clang
                pkgs.llvmPackages.lld
              ];
              buildInputs = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [
                pkgs.stdenv.cc.cc.lib
              ];
              installPhase = ''
                mkdir -p source $out/bin
                tar -xzf $src -C source
                cp source/blood $out/blood-real
                ${pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isDarwin ''
                  cp -R source/std-store $out/std-store
                ''}
                ${pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
                  # Native links need Nix's CRT/include paths, but cross-target IR
                  # compilation must not inherit Linux-only hardening flags.
                  cat > "$out/bin/blood-clang" <<'CLANG_EOF'
                  #!${pkgs.runtimeShell}
                  target="${pkgs.stdenv.hostPlatform.config}"
                  previous=
                  compile_only=no
                  linker_query=no
                  for arg in "$@"; do
                    if [ "$previous" = --target ] || [ "$previous" = -target ]; then
                      target="$arg"
                    fi
                    case "$arg" in
                      --target=*|-target=*) target="''${arg#*=}" ;;
                      -c|-S|-E|-fsyntax-only) compile_only=yes ;;
                      -print-prog-name=ld|-print-prog-name=ld.lld|-print-prog-name=ld.lld-*) linker_query=yes ;;
                    esac
                    previous="$arg"
                  done
                  if [ "$target" = "${pkgs.stdenv.hostPlatform.config}" ]; then
                    # Blood probes versioned linker names even when they came
                    # from a host /usr/bin outside PATH. Report the linker this
                    # driver actually uses, consistently with --ld-path below.
                    if [ "$linker_query" = yes ]; then
                      printf '%s\n' '${pkgs.llvmPackages.lld}/bin/ld.lld'
                      exit 0
                    fi
                    if [ "$compile_only" = yes ]; then
                      exec "${pkgs.llvmPackages.clang}/bin/clang" "$@"
                    fi
                    exec "${pkgs.llvmPackages.clang}/bin/clang" \
                      --ld-path='${pkgs.llvmPackages.lld}/bin/ld.lld' "$@"
                  else
                    exec "${pkgs.llvmPackages.clang.cc}/bin/clang" "$@"
                  fi
                  CLANG_EOF
                  chmod +x "$out/bin/blood-clang"
                ''}
                cat > $out/bin/blood <<EOF
                #!${pkgs.runtimeShell}
                export BLOOD_STD_STORE="$out/std-store"
                ${pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
                  export BLOOD_CC="$out/bin/blood-clang"
                  export BLOOD_LIBLLVM="${pkgs.llvmPackages.llvm.lib}/lib/libLLVM.so"
                  export BLOOD_LLVM_BIN="${pkgs.llvmPackages.lld}/bin"
                ''}
                exec "$out/blood-real" "\$@"
                EOF
                chmod +x $out/bin/blood
              '';
              postFixup = pkgs.lib.optionalString pkgs.stdenv.hostPlatform.isLinux ''
                # Patch only the executable, then regenerate its matching sysroot.
                # Patching or stripping sealed std-store files would invalidate them.
                autoPatchelf "$out/blood-real"
                mkdir -p "$TMPDIR/blood-source" "$TMPDIR/blood-home"
                cp -R ${bloodSource}/. "$TMPDIR/blood-source/"
                chmod -R u+w "$TMPDIR/blood-source"
                export HOME="$TMPDIR/blood-home"
                export BLOOD_CC="$out/bin/blood-clang"
                export BLOOD_LIBLLVM="${pkgs.llvmPackages.llvm.lib}/lib/libLLVM.so"
                export BLOOD_LLVM_BIN="${pkgs.llvmPackages.lld}/bin"
                "$BLOOD_CC" --version
                "$BLOOD_CC" -print-prog-name=ld.lld
                "$BLOOD_CC" -print-prog-name=ld.lld-23
                "$BLOOD_CC" -print-prog-name=ld.lld-21
                stat -Lc '%s %i %Y %Z %n' "$BLOOD_CC" "$BLOOD_LIBLLVM" "$BLOOD_LLVM_BIN/ld.lld"
                printf '%s\n' 'int main(void) { return 0; }' | \
                  "$BLOOD_CC" -x c - -o "$TMPDIR/clang-smoke"
                "$TMPDIR/clang-smoke"
                cd "$TMPDIR/blood-source"
                BLOOD_STD_STORE=0 BLOOD_CPU=generic \
                  "$out/blood-real" build --std-store "$out/std-store"
                mkdir "$TMPDIR/blood-smoke"
                cd "$TMPDIR/blood-smoke"
                printf '%s\n' 'Package { name: "smoke" }' > package.blood
                printf '%s\n' 'namespace smoke' \
                  'pub fn width() -> u64 { std.text.str_width("train") }' \
                  'test "native smoke" { assert width() == 5u64 }' > main.blood
                BLOOD_STD_STORE="$out/std-store" "$out/blood-real" check
                BLOOD_STD_STORE="$out/std-store" "$out/blood-real" test --engine native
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
