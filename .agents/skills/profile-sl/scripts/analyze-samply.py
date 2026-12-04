#!/usr/bin/env python3
"""Symbolize, summarize, and render a samply profile recorded by this skill.

Samply saves native frames as raw offsets relative to their owning library.
This script:

- resolves hex-address frames of the profiled binary with `atos` (macOS),
  demangling legacy Rust mangling, and falls back to a samply
  `--unstable-presymbolicate` `.syms.json` sidecar when one is present; hex
  frames of every other library keep a `library!0xoffset` label so offsets
  from different libraries cannot alias into one entry,
- applies each sample row's `weight` (samply coalesces identical stacks, so
  the row count is not the sample count),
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


def thread_lib_map(thread, libs):
    """Map a thread's resource index to its entry in the profile-level libs."""
    rt = thread.get("resourceTable")
    if not rt:
        return {}
    lib_col = rt.get("lib") or []
    count = rt.get("length", len(lib_col))
    out = {}
    for r in range(count):
        lib_i = lib_col[r] if r < len(lib_col) else None
        out[r] = libs[lib_i] if isinstance(lib_i, int) and 0 <= lib_i < len(libs) else None
    return out


def is_target_lib(lib_entry, binary):
    """True when a libs entry names the supplied --binary."""
    if not lib_entry or not binary:
        return False
    real = os.path.realpath(binary)
    for key in ("path", "debugPath"):
        v = lib_entry.get(key)
        if v and os.path.realpath(v) == real:
            return True
    name = os.path.basename(binary)
    for key in ("path", "debugPath", "name", "debugName"):
        v = lib_entry.get(key)
        if v and os.path.basename(v) == name:
            return True
    return False


def load_syms_sidecar(path):
    """Load a samply --unstable-presymbolicate sidecar as best-effort symbols.

    Returns {CODE_ID: {rva: (symbol, "file:line")}} built from the recorded
    address-to-symbol mapping (`known_addresses`: (rva, symbol_table index)
    pairs, one per address samply resolved). The sidecar format is explicitly
    unstable; a missing or unparsable file yields {}."""
    try:
        with open(path) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    st = d.get("string_table") or []

    def s(i):
        return st[i] if isinstance(i, int) and 0 <= i < len(st) else None

    out = {}
    for lib in d.get("data") or []:
        cid = (lib.get("code_id") or "").upper()
        table = lib.get("symbol_table") or []
        by_addr = {}
        for ka in lib.get("known_addresses") or []:
            if not isinstance(ka, list) or len(ka) != 2:
                continue
            rva, sym_i = ka
            if not isinstance(sym_i, int) or not 0 <= sym_i < len(table):
                continue
            entry = table[sym_i]
            sym = s(entry.get("symbol"))
            if not sym or sym == "UNKNOWN":
                continue
            loc = ""
            frames = entry.get("frames") or []
            if frames and isinstance(frames[0], dict):
                fr = frames[0]
                ffile, line = s(fr.get("file")), fr.get("line")
                if ffile:
                    loc = f"{ffile}:{line}" if line else ffile
            by_addr[rva] = (sym, loc)
        if cid and by_addr:
            out[cid] = by_addr
    return out


def sidecar_lookup(syms, lib_entry, offset):
    """The sidecar's recorded symbol for an exact address, or None.

    Samply records one known_addresses entry per resolved address and looks
    them up exactly; inferring ranges from the optional symbol `size` would
    attribute addresses of other functions to size-less symbols."""
    if not syms or not lib_entry:
        return None
    cid = (lib_entry.get("codeId") or "").upper()
    hit = syms.get(cid, {}).get(offset)
    if not hit:
        return None
    sym, loc = hit
    return f"{sym}  [{loc}]" if loc else sym


def build_resolver(profile, binary, syms=None):
    """Return one {func_index: label} dict per thread for hex-named frames.

    Samply stores native offsets relative to their owning library, so only
    the supplied binary's frames resolve against it (atos first, then an
    optional presymbolication sidecar). Every other library's hex frames keep
    a `library!0xoffset` label: resolving them against the binary would
    attach unrelated symbols, and equal offsets from different libraries
    would alias into one resolver entry. Hex frames with no resource
    information fall back to resolving against the binary (legacy profiles)."""
    libs = profile.get("libs") or []
    have_binary = bool(binary) and os.path.exists(binary)
    if binary and not have_binary:
        print(f"warning: --binary {binary} does not exist; hex frames stay unresolved",
              file=sys.stderr)
    use_atos = have_binary and bool(shutil.which("atos"))
    vmaddr = text_segment_vmaddr(binary) if use_atos else None
    if use_atos and vmaddr is None:
        print(f"warning: cannot read the __TEXT vmaddr from {binary} (otool failed);"
              " hex frames stay unresolved", file=sys.stderr)
        use_atos = False

    per_thread = []
    pending = []  # (thread_pos, func_index, offset, lib_entry, raw_name)
    for thread in profile.get("threads", []):
        labels = {}
        strings = thread.get("stringArray", [])
        ft = thread.get("funcTable") or {}
        names = ft.get("name") or []
        res = ft.get("resource")
        lib_map = thread_lib_map(thread, libs)
        for f_i in range(len(names)):
            raw = strings[names[f_i]]
            if not HEX_RE.fullmatch(raw):
                continue
            lib = None
            if res is not None and lib_map:
                lib = lib_map.get(res[f_i])
                if not is_target_lib(lib, binary):
                    labels[f_i] = f"{(lib or {}).get('name') or '?'}!{raw}"
                    continue
            elif not have_binary:
                labels[f_i] = raw  # nowhere to resolve against
                continue
            pending.append((len(per_thread), f_i, int(raw, 16), lib, raw))
        per_thread.append(labels)

    if pending and not use_atos and not syms:
        print("warning: atos unavailable and no sidecar; raw frames keep"
              " library!offset labels", file=sys.stderr)
    if pending and use_atos:
        resolved = atos_symbols(binary, sorted({off + vmaddr for _, _, off, _, _ in pending}))
        for tp, f_i, off, lib, raw in pending:
            sym = resolved.get(off + vmaddr)
            if sym:
                name, loc = demangle_legacy(sym)
                per_thread[tp][f_i] = f"{name}  [{loc}]" if loc else name
    for tp, f_i, off, lib, raw in pending:
        if f_i in per_thread[tp]:
            continue
        hit = sidecar_lookup(syms, lib, off) if lib else None
        if hit:
            per_thread[tp][f_i] = hit
        elif lib:
            per_thread[tp][f_i] = f"{lib.get('name') or '?'}!{raw}"
        else:
            per_thread[tp][f_i] = raw
    return per_thread


# ---------- aggregation ----------

def thread_chains(thread, labels):
    """Return a stack-index -> frame-label-chain function for one thread."""
    strings = thread["stringArray"]
    funcs = thread["funcTable"]
    frames = thread["frameTable"]
    stacks = thread["stackTable"]

    def frame_label(func_idx):
        if func_idx in labels:
            return labels[func_idx]
        return strings[funcs["name"][func_idx]]

    def chain(stack_idx):
        out = []
        while stack_idx is not None and stack_idx >= 0:
            out.append(frame_label(frames["func"][stacks["frame"][stack_idx]]))
            stack_idx = stacks["prefix"][stack_idx]
        out.reverse()
        return out

    return chain


def aggregate(profile, resolver):
    self_t, total_t, collapsed = {}, {}, {}
    n = 0
    for ti, thread in enumerate(profile.get("threads", [])):
        samples = thread.get("samples") or {}
        labels = resolver[ti] if ti < len(resolver) else {}
        chain = thread_chains(thread, labels)
        weights = samples.get("weight") or []
        for i in range(samples.get("length", 0)):
            w = weights[i] if i < len(weights) else 1  # absent weight column: 1
            c = chain(samples["stack"][i])
            if not c:
                continue
            n += w
            self_t[c[-1]] = self_t.get(c[-1], 0) + w
            for f in sorted(set(c)):  # sorted: stable table order across runs
                total_t[f] = total_t.get(f, 0) + w
            key = ";".join(c)
            collapsed[key] = collapsed.get(key, 0) + w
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
    ap.add_argument("--syms", help="samply presymbolication sidecar (.syms.json);"
                                   " default: <profile without .json>.syms.json when present")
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

    syms = {}
    syms_path = args.syms
    if not syms_path and args.profile.endswith(".json"):
        candidate = args.profile[: -len(".json")] + ".syms.json"
        if os.path.exists(candidate):
            syms_path = candidate
    if syms_path:
        syms = load_syms_sidecar(syms_path)
        if syms:
            print(f"loaded presymbolication sidecar {syms_path} ({len(syms)} libraries)",
                  file=sys.stderr)
        else:
            print(f"warning: {syms_path} has no usable symbol tables", file=sys.stderr)

    resolver = build_resolver(profile, args.binary, syms)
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
