#!/usr/bin/env python3
"""Run a command as a profiler's direct child under a fixed-size PTY.

Why this exists: samply only samples the process it spawns directly. Profiling
`sl` through `asciinema rec -c run.sh` captures the asciinema process instead,
because sl is a grandchild behind sh. This supervisor allocates a PTY, makes
the PTY slave the child's controlling terminal, and execs the profiler so the
target binary is samply's direct child.

The raw terminal output is written to <output-dir>/ptyout.bin so a workload
run can still be checked for rendered frames. This is a diagnostic capture,
not an asciicast; use the verify-sl recorders when a replayable cast is needed.

macOS and Linux are supported. Example:

  python3 samply-pty.py --output-dir evidence/run --stdin cars.txt -- \
    target/release/sl
"""

import argparse
import fcntl
import os
import platform
import pty
import shutil
import struct
import subprocess
import sys
import termios


def parse_args(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output-dir", required=True, help="directory for ptyout.bin")
    ap.add_argument("--profile", required=True, help="samply profile output path (.json)")
    ap.add_argument("--samply", default="samply", help="samply binary (default: PATH lookup)")
    ap.add_argument("--cols", type=int, default=80)
    ap.add_argument("--rows", type=int, default=24)
    ap.add_argument("--stdin", help="file to feed the target's stdin (for example a cars fixture)")
    ap.add_argument("--rate", type=int, default=1000, help="sampling rate in Hz (default 1000)")
    # argparse must see -h/--help before the manual "--" split claims them,
    # but only when they belong to this script; a help flag after "--" is the
    # target command's and must be forwarded to it.
    sep = argv.index("--") if "--" in argv else len(argv)
    if "-h" in argv[:sep] or "--help" in argv[:sep]:
        ap.parse_args(argv[:sep])
    # Split on "--" manually: argparse REMAINDER and "--" interact badly.
    if "--" in argv:
        idx = argv.index("--")
        known, cmd = argv[:idx], argv[idx + 1:]
    else:
        known, cmd = argv, []
    if not cmd:
        ap.error("no command after --")
    args = ap.parse_args(known)
    if args.stdin and not os.path.isfile(args.stdin):
        ap.error(f"--stdin file not found: {args.stdin}")
    args.cmd = cmd
    return args


def main(argv):
    args = parse_args(argv)
    os.makedirs(args.output_dir, exist_ok=True)

    samply = args.samply
    if samply == "samply":
        found = shutil.which("samply")
        if not found:
            print("error: samply not found on PATH", file=sys.stderr)
            return 2
        samply = found

    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", args.rows, args.cols, 0, 0))

    stdin_file = open(args.stdin, "rb") if args.stdin else subprocess.DEVNULL
    env = os.environ.copy()
    # Profiler children resolve binaries through PATH; keep tool directories.
    for extra in (os.path.dirname(samply),):
        if extra and extra not in env.get("PATH", "").split(os.pathsep):
            env["PATH"] = extra + os.pathsep + env.get("PATH", "")

    def prep():
        # The child (samply) inherits the PTY slave as stdout; give it its own
        # session so the target's crossterm raw mode and /dev/tty opens work.
        os.close(slave)
        os.setsid()
        fcntl.ioctl(1, termios.TIOCSCTTY, 0)

    cmd = [samply, "record", "--save-only", "--rate", str(args.rate), "-o", args.profile]
    if platform.system() == "Linux":
        # Raw-address Linux captures are unidentifiable: the analyzer's atos
        # path is macOS-only. Newer samply embeds symbols via
        # --presymbolicate; older builds write a .syms.json sidecar with
        # --unstable-presymbolicate, which analyze-samply.py reads.
        samply_help = subprocess.run([samply, "record", "--help"],
                                     capture_output=True, text=True).stdout
        for flag in ("--presymbolicate", "--unstable-presymbolicate"):
            if flag in samply_help:
                cmd.append(flag)
                print(f"note: Linux capture with {flag}", file=sys.stderr)
                break
        else:
            print("warning: this samply has no presymbolication flag;"
                  " the Linux capture may be address-only", file=sys.stderr)
    cmd += ["--"] + args.cmd

    proc = subprocess.Popen(
        cmd,
        stdin=stdin_file, stdout=slave, stderr=slave, env=env, preexec_fn=prep,
    )
    os.close(slave)

    out_path = os.path.join(args.output_dir, "ptyout.bin")
    buf = bytearray()
    try:
        while True:
            data = os.read(master, 65536)
            if not data:
                break
            buf += data
    except OSError:
        pass
    os.close(master)
    rc = proc.wait()
    with open(out_path, "wb") as f:
        f.write(bytes(buf))
    print(f"samply exit {rc}; captured {len(buf)} PTY bytes to {out_path}")
    if rc != 0:
        print("error: profiler run failed; no profile is evidence", file=sys.stderr)
        # The profiler's stderr goes to the PTY, so the cause (for example
        # samply's "Unknown(1100)" when a sandbox blocks process sampling) is
        # only in the captured bytes. Surface a tail instead of hiding it in
        # ptyout.bin.
        tail = bytes(buf[-400:]).decode("utf-8", "replace").replace("\r", " ")
        print(f"pty tail: {tail.strip()!r}", file=sys.stderr)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
