use std::{env, path::PathBuf, process::Command};

/// Resolves the Blood executable: the `BLOOD` override, `blood` on `PATH`, then the
/// standard install directories used by the official installer. An explicit override is
/// authoritative: a bad override must fail, not silently select a different compiler.
fn blood_executable() -> Option<PathBuf> {
    if let Some(configured) = env::var_os("BLOOD") {
        return Some(PathBuf::from(configured));
    }
    let mut candidates: Vec<PathBuf> = Vec::new();
    candidates.push(PathBuf::from("blood"));
    if let Ok(home) = env::var("HOME") {
        let home = PathBuf::from(home);
        candidates.push(home.join(".blood/bin/blood"));
        candidates.push(home.join(".local/blood/blood"));
    }
    candidates.into_iter().find(|candidate| {
        Command::new(candidate)
            .arg("--version")
            .output()
            .map(|output| output.status.success())
            .unwrap_or(false)
    })
}

fn main() {
    println!("cargo:rerun-if-env-changed=PATH");
    println!("cargo:rerun-if-env-changed=BLOOD");
    println!("cargo:rerun-if-env-changed=HOME");
    println!("cargo:rerun-if-env-changed=BLOOD_CC");
    println!("cargo:rerun-if-env-changed=BLOOD_AR");
    println!("cargo:rerun-if-env-changed=BLOOD_STD_STORE");
    println!("cargo:rerun-if-changed=blood");

    let target_os = env::var("CARGO_CFG_TARGET_OS").unwrap_or_default();
    let target_arch = env::var("CARGO_CFG_TARGET_ARCH").unwrap_or_default();
    let supported = matches!(
        (target_os.as_str(), target_arch.as_str()),
        ("macos", "aarch64") | ("linux", "x86_64") | ("linux", "aarch64")
    );
    assert!(
        supported,
        "the Blood renderer does not support {target_os}/{target_arch}"
    );

    let Some(blood) = blood_executable() else {
        panic!("Blood 0.0.19 must be installed and available on PATH, or named by BLOOD");
    };

    let manifest = PathBuf::from(env::var_os("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR"));
    let blood_dir = manifest.join("blood");
    let out_dir = PathBuf::from(env::var_os("OUT_DIR").expect("OUT_DIR"));
    let library = out_dir.join("libsl_blood.a");

    println!("cargo:rerun-if-changed={}", blood_dir.display());

    // Resolve a relative override before changing the compiler's working directory.
    let blood = if blood.components().count() > 1 && blood.is_relative() {
        env::current_dir()
            .expect("build working directory")
            .join(blood)
    } else {
        blood
    };
    let mut command = Command::new(&blood);
    command
        .current_dir(&blood_dir)
        // Packaged CLI binaries must retain Rust's generic target CPU baseline,
        // not Blood's default x86-64-v3 / Linux ARMv8.2 instruction requirements.
        .env("BLOOD_CPU", "generic")
        .arg("build")
        .arg("libsl")
        .arg("--emit")
        .arg("staticlib")
        .arg("--target")
        .arg(env::var("TARGET").expect("TARGET is set by Cargo"))
        .arg("-o")
        .arg(&library);
    if env::var("PROFILE").as_deref() == Ok("release") {
        command.arg("--release");
    }

    let status = command
        .status()
        .expect("failed to run blood; install Blood and ensure it is on PATH");
    assert!(status.success(), "blood native staticlib build failed");

    println!("cargo:rustc-link-search=native={}", out_dir.display());
    println!("cargo:rustc-link-lib=static=sl_blood");
}
