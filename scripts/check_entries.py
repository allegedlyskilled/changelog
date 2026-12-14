#!/usr/bin/env python3
"""Flag changelog lines that read like generated text: em dashes, hype and
AI vocabulary, -ing tack-ons, negative parallelism, filler, bold-label
bullets, emoji, curly quotes and tool attribution.

Usage:
  check_entries.py [repo-path] [--base REF]   lines added to changelogs and fragments since REF (default HEAD)
  check_entries.py --file PATH ...            every line of the given files ("-" reads stdin)

Exits 1 when something needs rewording. Advisory: a hit is a prompt to
reread the line, and a word the project itself uses (a flag called --robust)
is fine to keep.
"""
import pathlib, re, subprocess, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from changelog_context import detect_mechanism, is_changelog_path, sh  # noqa: E402

WORDS = {
    "hype": r"robust|seamless(?:ly)?|powerful|intuitive|effortless(?:ly)?|cutting-edge|state-of-the-art|game-?changer|"
            r"revolutionary|groundbreaking|world-class|blazing(?:ly)?|supercharge[sd]?|elevate[sd]?|empower(?:s|ed)?|"
            r"streamlined?|comprehensive|exciting|delightful|vibrant|boasts?",
    "AI vocabulary": r"additionally|delve[sd]?|leverag(?:e|es|ed|ing)|utiliz(?:e|es|ed|ing)|enhance(?:s|d|ment|ments)?|"
                     r"foster(?:s|ed)?|garner(?:s|ed)?|pivotal|crucial|showcas(?:e|es|ed|ing)|tapestry|testament|"
                     r"underscor(?:es|ed|ing)|intricate|interplay|holistic|myriad|plethora|journey",
    "vague": r"various (?:improvements|fixes|enhancements)|(?:minor|several|general|other) (?:improvements|enhancements|fixes)|"
             r"bug fixes and improvements|under the hood|quality of life",
    "filler": r"in order to|due to the fact|the ability to|it is (?:important|worth) (?:to note|noting)|at this point in time|"
              r"(?:now )?(?:users|you) (?:are now able|now have the ability)",
    "hedging": r"potentially|should (?:now )?help|may help|aims to|is designed to",
    "copula avoidance": r"serves as|stands as|functions as|acts as a",
    "negative parallelism": r"not (?:just|only|merely)\b",
    "-ing tack-on": r", (?:ensuring|enabling|allowing|providing|highlighting|reflecting|showcasing|fostering|"
                    r"contributing to|resulting in|leading to|making it)\b",
    # phrasing only: a product named in an entry ("Cursor position is kept", "Claude Code plugin") is fine
    "attribution": r"ai[- ](?:generated|assisted|written)|co-authored-by|"
                   r"(?:written|generated|authored|created|drafted|made) (?:by|with|using) "
                   r"(?:ai|an? (?:ai|llm|agent|assistant)|claude|chatgpt|copilot|cursor|grok|gemini)",
}
RULES = [(name, re.compile(rf"\b(?:{rx})\b", re.I)) for name, rx in WORDS.items()]
CHARS = [
    ("em or en dash", re.compile("[—–]")),
    ("curly quotes", re.compile("[‘’“”]")),
    ("emoji", re.compile("[\U0001F300-\U0001FAFF☀-➿⭐✅]")),
    ("exclamation mark", re.compile(r"\w!(?:\s|$)")),
]
BOLD_LABEL = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\*\*([^*]+?)\*\*")
OK_LABELS = {"breaking", "breaking change", "breaking changes", "deprecated", "security", "removed"}

def _clean(line):
    """Drop inline code, link targets and URLs, which hold names, not prose."""
    line = re.sub(r"`[^`]*`", "", line)
    line = re.sub(r"\]\([^)]*\)", "]", line)
    return re.sub(r"https?://\S+", "", line)

def lint(lines, house_labels=()):
    """lines: iterable of (where, text). Returns [(where, text, [problems])]."""
    labels = OK_LABELS | {l.lower().rstrip(":") for l in house_labels}
    out = []
    for where, text in lines:
        t = _clean(text)
        if not t.strip() or t.lstrip().startswith(("<!--", "```")):
            continue
        hits = [f"{n} ({m.group(0)})" for n, rx in RULES for m in [rx.search(t)] if m]
        hits += [n for n, rx in CHARS if rx.search(t)]
        b = BOLD_LABEL.match(text)
        if b and b.group(1).lower().rstrip(":").strip() not in labels:
            hits.append(f"bold label ({b.group(1)})")
        if hits:
            out.append((where, text.strip(), hits))
    return out

def bold_labels(text):
    return {m.group(1) for m in map(BOLD_LABEL.match, text.splitlines()) if m}

def added_lines(repo, base="HEAD", mech=None):
    """Lines added to changelog files and fragments between base and the working tree,
    including untracked fragment files. Also returns the bold labels each file already used."""
    mech = mech or detect_mechanism(repo)
    tracked = sh(repo, "diff", "--name-only", base).splitlines()
    untracked = sh(repo, "ls-files", "--others", "--exclude-standard").splitlines()
    lines, labels = [], set()
    for f in tracked:
        if not is_changelog_path(f, mech):
            continue
        labels |= bold_labels(sh(repo, "show", f"{base}:{f}"))
        for l in sh(repo, "diff", "-U0", base, "--", f).splitlines():
            if l.startswith("+") and not l.startswith("+++"):
                lines.append((f, l[1:]))
    for f in untracked:
        if is_changelog_path(f, mech):
            lines += [(f, l) for l in (pathlib.Path(repo) / f).read_text(errors="replace").splitlines()
                      if not re.match(r"^(---|['\"]?[\w@/.-]+['\"]?:\s*(patch|minor|major)\s*$)", l)]
    return lines, labels

def report(hits):
    return "\n".join(f"- {w}: \"{t[:120]}\" -> {', '.join(h)}" for w, t, h in hits)

def main():
    args = sys.argv[1:]
    if "--file" in args:
        lines = []
        for p in args[args.index("--file") + 1:]:
            text = sys.stdin.read() if p == "-" else pathlib.Path(p).read_text(errors="replace")
            lines += [(f"{p}:{i}", l) for i, l in enumerate(text.splitlines(), 1)]
        hits = lint(lines)
    else:
        repo = args[0] if args and not args[0].startswith("--") else "."
        base = args[args.index("--base") + 1] if "--base" in args else "HEAD"
        top = sh(repo, "rev-parse", "--show-toplevel")
        if not top:
            print("not a git repository:", repo); sys.exit(2)
        lines, labels = added_lines(top, base)
        hits = lint(lines, labels)
    if hits:
        print(report(hits)); sys.exit(1)
    print("no tells found")

if __name__ == "__main__":
    main()
