#!/usr/bin/env python3
"""Symbolize, summarize, and render a samply profile recorded by this skill.

Samply saves raw addresses on macOS; on Linux the profile is usually already
symbolicated. This script:

- resolves hex-address frames of the profiled binary with `atos` (macOS),
  demangling legacy Rust mangling,
- prints self/total tables over all threads and over a "running" subset that
  excludes a pacing-wait branch (default: crossterm::event::poll, the ~40 ms
  deliberate sleep in apps/sl/src/main.rs),
- writes collapsed-symbolized.txt (flamegraph.pl input format),
- optionally renders flamegraph.svg (no external dependencies), and
- with --svg --running-svg, also renders flamegraph-running.svg with the
  pacing-wait branch removed.

Caveats to report alongside the numbers: `atos` labels addresses with the
nearest preceding symbol, so syscall/third-party frames inside a statically
linked binary can be mislabeled; treat those as approximate.

Usage:
  python3 analyze-samply.py --profile evidence/run/samply-profile.json \
    --binary target/release/sl --svg
"""

import argparse
import colorsys
import gzip
import html
import json
import os
import re
import shutil
import subprocess
import sys

HEX_RE = re.compile(r"^0x[0-9a-fA-F]+$")
IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


# ---------- symbolication ----------

def text_segment_vmaddr(binary):
    """Return the __TEXT segment vmaddr of a Mach-O binary, or None."""
    try:
        out = subprocess.run(["otool", "-l", binary], capture_output=True,
                             text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    lines = out.splitlines()
    for i, line in enumerate(lines):
        if "segname __TEXT" in line:
            for follow in lines[i:i + 6]:
                m = re.search(r"vmaddr\s+(0x[0-9a-f]+)", follow)
                if m:
                    return int(m.group(1), 16)
    return None


def atos_arch(binary):
    """Return the atos -arch name for a thin Mach-O binary, or None."""
    try:
        with open(binary, "rb") as f:
            head = f.read(8)
    except OSError:
        return None
    if head[:4] not in (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe"):
        return None  # fat or unrecognized; let atos pick its default arch
    cputype = int.from_bytes(head[4:8], "little")
    return {0x0100000C: "arm64", 0x0200000C: "arm64_32",
            0x01000007: "x86_64"}.get(cputype)


def atos_symbols(binary, vmaddrs):
    """Batch-resolve vmaddrs with atos; returns {vmaddr: symbol}."""
    resolved = {}
    if not shutil.which("atos"):
        return resolved
    arch = atos_arch(binary)
    arch_args = ["-arch", arch] if arch else []
    chunk = 400
    for start in range(0, len(vmaddrs), chunk):
        batch = vmaddrs[start:start + chunk]
        proc = subprocess.run(
            ["atos", "-o", binary] + arch_args
            + ["-l", hex(text_segment_vmaddr(binary) or 0x100000000)]
            + [hex(a) for a in batch],
            capture_output=True, text=True)
        if proc.returncode != 0:
            continue
        for addr, sym in zip(batch, proc.stdout.splitlines()):
            resolved[addr] = sym.strip()
    return resolved


def _parse_segments(body, start):
    """Maximal run of <decimal len><ident> segments starting at `start`.

    Legacy mangling inserts an extra '_' after the length prefix when the
    identifier starts with '_' (e.g. 28 + '_' + '__rust_begin_short_backtrace',
    the prefix counting the identifier itself). Try that separator reading
    first: a plain read of an underscore-led name also matches IDENT_RE but
    silently truncates it."""
    i = start
    segs = []
    while i < len(body):
        m = re.match(r"\d{1,3}", body[i:])
        if not m:
            i += 1
            if segs:
                break
            continue
        n = int(m.group(0))
        j = i + len(m.group(0))
        seps = (1,) if j < len(body) and body[j] == "_" else ()
        ident, used = None, 0
        for sep in seps + (0,):
            cand = body[j + sep:j + sep + n]
            if len(cand) == n and IDENT_RE.fullmatch(cand):
                ident, used = cand, sep
                break
        if ident is None:
            if segs:
                break
            i = j
            continue
        segs.append(ident)
        i = j + used + n
    return segs


def demangle_legacy(sym):
    """Decode <decimal len><ident> path runs from legacy Rust mangling.

    Tries every start offset and keeps the longest segment run, so crate-hash
    fragments cannot beat the real crate::module::func path."""
    loc_m = re.search(r"\(([^)]+)\)\s*$", sym)
    loc = loc_m.group(1) if loc_m else ""
    body = sym.split(" (in")[0]
    best = []
    for start in range(len(body)):
        segs = _parse_segments(body, start)
        if len(segs) > len(best):
            best = segs
    if best:
        return "::".join(best), loc
    text = body if len(body) <= 50 else body[:49] + "\u2026"
    return text, loc


def build_resolver(profile, binary):
    """Return (offset_hex -> label) for hex-named frames of the main binary."""
    dmap = {}
    if not binary or not os.path.exists(binary):
        return dmap
    offsets = set()
    for thread in profile.get("threads", []):
        strings = thread["stringArray"]
        for name in thread["funcTable"]["name"]:
            s = strings[name]
            if HEX_RE.fullmatch(s):
                offsets.add(int(s, 16))
    if not offsets:
        return dmap  # already symbolicated (e.g. Linux samply profiles)
    if not shutil.which("atos"):
        print("warning: atos not found; hex frames stay as raw addresses", file=sys.stderr)
        return dmap
    vmaddr = text_segment_vmaddr(binary)
    if vmaddr is None:
        print(f"warning: cannot read the __TEXT vmaddr from {binary} (otool failed);"
              " hex frames stay as raw addresses", file=sys.stderr)
        return dmap
    resolved = atos_symbols(binary, sorted(a + vmaddr for a in offsets))
    for addr, sym in resolved.items():
        offset = "0x%x" % (addr - vmaddr)
        name, loc = demangle_legacy(sym)
        dmap[offset] = f"{name}  [{loc}]" if loc else name
    return dmap


# ---------- aggregation ----------

def thread_chains(thread, resolver):
    strings = thread["stringArray"]
    funcs = thread["funcTable"]
    frames = thread["frameTable"]
    stacks = thread["stackTable"]

    def label(name):
        if name in resolver:
            return resolver[name]
        return name

    def fname(stack_idx):
        return strings[funcs["name"][frames["func"][stacks["frame"][stack_idx]]]]

    def chain(stack_idx):
        out = []
        while stack_idx is not None and stack_idx >= 0:
            out.append(label(fname(stack_idx)))
            stack_idx = stacks["prefix"][stack_idx]
        out.reverse()
        return out

    return chain


def aggregate(profile, resolver):
    self_t, total_t, collapsed = {}, {}, {}
    n = 0
    for thread in profile.get("threads", []):
        samples = thread.get("samples") or {}
        chain = thread_chains(thread, resolver)
        for i in range(samples.get("length", 0)):
            c = chain(samples["stack"][i])
            if not c:
                continue
            n += 1
            self_t[c[-1]] = self_t.get(c[-1], 0) + 1
            for f in sorted(set(c)):  # sorted: stable table order across runs
                total_t[f] = total_t.get(f, 0) + 1
            key = ";".join(c)
            collapsed[key] = collapsed.get(key, 0) + 1
    return n, self_t, total_t, collapsed


# ---------- SVG ----------

def render_svg(collapsed, total, path, title):
    class Node:
        __slots__ = ("name", "value", "children")

        def __init__(self, name):
            self.name = name
            self.value = 0
            self.children = {}

    root = Node("all")
    for stack, value in collapsed.items():
        node = root
        for frame in stack.split(";"):
            node = node.children.setdefault(frame, Node(frame))
            node.value += value
    root.value = total

    row, width = 16, 1600
    boxes = []

    def walk(node, depth, x0):
        w = width * node.value / total if total else 0
        boxes.append((depth, x0, w, node.name, node.value))
        x = x0
        for _, child in sorted(node.children.items(), key=lambda kv: -kv[1].value):
            walk(child, depth + 1, x)
            x += width * child.value / total

    walk(root, 0, 0.0)
    max_depth = max((b[0] for b in boxes), default=0)
    height = (max_depth + 1) * row + 40

    def color(name):
        if "poll" in name.lower():
            return "#6baed6"  # pacing wait stands out
        h = 0
        for ch in name:
            h = (h * 31 + ord(ch)) & 0xFFFFFFFF
        r, g, b = colorsys.hls_to_rgb((h % 40) / 360.0 + 0.02,
                                      0.5 + ((h >> 8) % 20) / 100.0, 0.75)
        return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255))

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'font-family="Menlo,monospace" font-size="11">',
           f'<rect width="{width}" height="{height}" fill="white"/>',
           f'<text x="8" y="16" font-size="13" font-weight="bold">{html.escape(title)}'
           f' — {total} samples</text>']
    for depth, x0, w, name, value in boxes:
        if w < 0.5:
            continue
        y = height - 24 - (depth + 1) * row
        out.append(f"<g><title>{html.escape(name)} — {value} samples "
                   f"({100 * value / total:.2f}%)</title>")
        out.append(f'<rect x="{x0:.2f}" y="{y}" width="{max(w - 0.3, 0.3):.2f}" '
                   f'height="{row - 1}" fill="{color(name)}" stroke="white" stroke-width="0.3"/>')
        if w > 4:
            max_chars = int(w / 6.2)
            label = name if len(name) <= max_chars else name[:max(1, max_chars - 1)] + "…"
            out.append(f'<text x="{x0 + 3:.2f}" y="{y + 11.5}">{html.escape(label)}</text>')
        out.append("</g>")
    out.append("</svg>")
    with open(path, "w") as f:
        f.write("\n".join(out))


# ---------- main ----------

def top(title, table, denom, limit):
    print(f"\n== {title} ==")
    for name, count in sorted(table.items(), key=lambda x: -x[1])[:limit]:
        print(f"{100 * count / denom:6.2f}% {count:6d}  {name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--profile", required=True)
    ap.add_argument("--binary", help="profiled binary for macOS symbolication (e.g. target/release/sl)")
    ap.add_argument("--svg", action="store_true", help="write flamegraph.svg next to the collapsed file")
    ap.add_argument("--running-svg", action="store_true",
                    help="with --svg, also write flamegraph-running.svg with the "
                         "--exclude-running branch removed")
    ap.add_argument("--collapsed", help="collapsed-stack output path (default: <profile dir>/collapsed-symbolized.txt)")
    ap.add_argument("--exclude-running", default="crossterm::event::poll",
                    help="substring marking the pacing-wait branch excluded from the running view ('' disables)")
    ap.add_argument("--title", default="profile")
    args = ap.parse_args()

    opener = gzip.open if args.profile.endswith(".gz") else open
    with opener(args.profile, "rt") as f:
        profile = json.load(f)

    resolver = build_resolver(profile, args.binary)
    n, self_t, total_t, collapsed = aggregate(profile, resolver)
    if n == 0:
        print("error: profile has no samples", file=sys.stderr)
        return 1

    print(f"samples: {n}")
    top("SELF (top 15, all threads)", self_t, n, 15)
    top("TOTAL (top 20, all threads)", total_t, n, 20)

    if args.exclude_running:
        running = sum(v for k, v in collapsed.items() if args.exclude_running not in k)
        if running:
            rself, rtotal = {}, {}
            for k, v in collapsed.items():
                if args.exclude_running in k:
                    continue
                frames = k.split(";")
                rself[frames[-1]] = rself.get(frames[-1], 0) + v
                for f in sorted(set(frames)):
                    rtotal[f] = rtotal.get(f, 0) + v
            print(f"\nrunning (excluding '{args.exclude_running}'): {running} samples")
            top("SELF (running only)", rself, running, 15)
            top("TOTAL (running only)", rtotal, running, 15)

    out_dir = os.path.dirname(os.path.abspath(args.profile))
    collapsed_path = args.collapsed or os.path.join(out_dir, "collapsed-symbolized.txt")
    with open(collapsed_path, "w") as f:
        for k, v in sorted(collapsed.items(), key=lambda x: -x[1]):
            f.write(f"{k} {v}\n")
    print(f"\nwrote {collapsed_path} ({len(collapsed)} stacks)")

    if args.svg:
        svg_path = os.path.join(out_dir, "flamegraph.svg")
        render_svg(collapsed, n, svg_path, args.title)
        print(f"wrote {svg_path}")
        if args.running_svg and args.exclude_running:
            running_collapsed = {k: v for k, v in collapsed.items()
                                 if args.exclude_running not in k}
            running_total = sum(running_collapsed.values())
            if running_total:
                running_path = os.path.join(out_dir, "flamegraph-running.svg")
                render_svg(running_collapsed, running_total, running_path,
                           f"{args.title} - running only ({args.exclude_running} excluded)")
                print(f"wrote {running_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
