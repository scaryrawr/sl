FROM ghcr.io/scaryrawr/fedora-base:45

# RPMs must use Fedora's native toolchain rather than link against the Nix store.
# clang/lld match the spec's native BuildRequires.
RUN dnf install -y dnf-plugins-core cargo @c-development @rpm-development-tools rpkg clang lld \
    && dnf clean all

# The Nix feature installs this local flake after the base image is built.
# package.json is needed by the flake's Bun version assertion.
COPY flake.nix flake.lock package.json /opt/sl-toolchain/
