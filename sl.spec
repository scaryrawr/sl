Name:       {{{ git_dir_name }}}
Version:    {{{ git_dir_version lead=6 }}}
Release:    1%{?dist}
Summary:    SL (Steam Locomotive) runs across your terminal when you type "sl" as you meant to type "ls".

License:    SL
URL:        https://github.com/scaryrawr/sl
VCS:        {{{ git_dir_vcs }}}

Source:    {{{ git_dir_pack }}}
# Blood is a pinned build-time toolchain, not a packaged Fedora dependency, so the
# release tarballs for BOTH arches must be in the SRPM, even when it is produced
# on x86_64 and then rebuilt by Copr on aarch64.
%global blood_version 0.0.19
Source1:   https://github.com/anomalyco/blood/releases/download/v%{blood_version}/blood-%{blood_version}-linux-x86_64.tar.gz
Source2:   https://github.com/anomalyco/blood/releases/download/v%{blood_version}/blood-%{blood_version}-linux-arm64.tar.gz

BuildRequires:  cargo
BuildRequires:  rust
BuildRequires:  clang >= 16
BuildRequires:  lld
ExclusiveArch:  x86_64 aarch64

%description
SL (Steam Locomotive) runs across your terminal when you type "sl" as you meant to type "ls".

%files
%{_bindir}/%{name}
%{_mandir}/man1/%{name}.1*
%license LICENSE
%{bash_completions_dir}/sl.bash
%{fish_completions_dir}/sl.fish
%{zsh_completions_dir}/_sl

%prep
{{{ git_dir_setup_macro }}}

%build
# Extract the bundled Blood toolchain and point the build at it. clang comes from
# BuildRequires, so this runs the same way in a clean Copr chroot.
mkdir -p blood-toolchain
%ifarch x86_64
echo '1ed9c1a22f26a5de04901a0cd2ac4e5dc86fc74dc1151231d30cc01f88a1b9c8  %{SOURCE1}' | sha256sum -c -
tar xzf "%{SOURCE1}" -C blood-toolchain
%endif
%ifarch aarch64
echo '248d179c4d42c238a05ab8508b5de2c9ee32782290532274e8056393e46d1e90  %{SOURCE2}' | sha256sum -c -
tar xzf "%{SOURCE2}" -C blood-toolchain
%endif
export BLOOD="$(pwd)/blood-toolchain/blood"
export BLOOD_STD_STORE="$(pwd)/blood-toolchain/std-store"
export BLOOD_CC="$(command -v clang)"
COMPLETION_DIR="$(pwd)/completions" cargo build --locked --release

%check
./target/release/sl -h
./target/release/sl -V

%install
install -Dpm 0755 target/release/sl         %{buildroot}%{_bindir}/sl
install -Dpm 0644 completions/sl.1          %{buildroot}%{_mandir}/man1/sl.1
install -Dpm 0644 sl.1.ja                   %{buildroot}%{_mandir}/man1/sl.1.ja
install -Dpm 0644 completions/sl.bash -t    %{buildroot}%{bash_completions_dir}
install -Dpm 0644 completions/sl.fish -t    %{buildroot}%{fish_completions_dir}
install -Dpm 0644 completions/_sl -t        %{buildroot}%{zsh_completions_dir}

%changelog
{{{ git_dir_changelog }}}
