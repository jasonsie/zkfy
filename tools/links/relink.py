"""The wiki and Markdown links of eligible notes: where they are, and what they become when the note they
lead to is renamed or moved. Nothing here writes.
"""
from __future__ import annotations

import os
from pathlib import Path, PurePosixPath
import re
import sys
from urllib.parse import quote, unquote

PLUGIN = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(PLUGIN / folder) for folder in ("git", "tools/links", "scripts")]
import knowledge as K  # noqa: E402

EXTERNAL = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:|#")
FILE_LINK = re.compile(r"\[[^\]\n]*\]\(([^\s)]+)\)")  # images too, which K.MDLINK leaves out


def link_target(match):
    """The target a wiki or Markdown link's match names, anchor included."""
    return match[1].partition("|")[0].strip() if match[0].endswith("]]") else unquote(match[1])


def leads_to(note):
    return lambda status, hits: hits == [note] and status in ("ok", "anchor")


def links_in(corpus, path, wanted):
    """[(line number, line, its links that `wanted(status, hits)` takes)]: prose and frontmatter, code left out."""
    note, lines = corpus.notes[path], corpus.snapshot.read(path).decode("utf-8").splitlines()
    first = note.lines[0][0] if note.lines else len(lines) + 1
    prose = {number for number, _ in K.prose_lines(note.lines)}
    found = []
    for number, line in enumerate(lines, 1):
        if number >= first and number not in prose:
            continue
        code = K.inline_code_spans(line) if number >= first else []
        patterns = (K.WIKI, K.MDLINK) if number >= first else (K.WIKI,)
        links = [m for pattern in patterns for m in pattern.finditer(line)
                 if not any(a <= m.start() < b for a, b in code) and wanted(*corpus.resolve(link_target(m), path))]
        if links:
            found.append((number, line, sorted(links, key=lambda m: m.start())))
    return found


def with_links(line, links, text_of):
    for match in reversed(links):
        line = line[:match.start()] + text_of(match) + line[match.end():]
    return line


def renamed(corpus, path, match, old, new):
    """The link's text, written in `path`, once `old` is at `new`; unchanged when it still holds."""
    if match[0].endswith("]]"):
        name, bar, alias = match[1].partition("|")
        escape = "\\" if name.endswith("\\") else ""  # a table cell's escaped pipe
        target, hashmark, anchor = name.rstrip("\\").partition("#")
        written = target.strip()
        if not written or corpus.resolve(written, path)[1] != [old]:
            return match[0]
        stem = written[:-3] if written.endswith(".md") else written
        if "/" in stem and stem.casefold() == old[:-3].casefold():
            new_name = new[:-3]
        elif stem.casefold() == PurePosixPath(old).stem.casefold():
            new_name = PurePosixPath(new).stem
        else:
            return match[0]  # an alias, which the note keeps
        new_name += ".md" if written.endswith(".md") else ""
        if new_name == written:
            return match[0]
        return f"{match[0][:match[0].index('[[')]}[[{new_name}{hashmark}{anchor}{escape}{bar}{alias}]]"
    raw, hashmark, anchor = match[1].partition("#")
    written = unquote(raw)
    if not written or EXTERNAL.match(match[1]):
        return match[0]
    hits = corpus.resolve(written, path)[1]
    if len(hits) != 1:
        return match[0]
    if hits == [old]:
        destination = new
    elif path == old and corpus.resolve(written, new)[1] != hits:  # relative to the folder the note leaves
        destination = hits[0]
    else:
        return match[0]
    destination = destination if written.endswith(".md") else destination[:-3]
    start, end = match.start(1) - match.start(), match.end(1) - match.start()
    return match[0][:start] + quote(destination, safe="/") + hashmark + anchor + match[0][end:]


def renamed_line(corpus, path, line, old, new):
    """One line that is not in the corpus yet (a line a run proposes), as it reads once `old` is at `new`."""
    code = K.inline_code_spans(line)
    links = sorted((m for pattern in (K.WIKI, K.MDLINK) for m in pattern.finditer(line)
                    if not any(a <= m.start() < b for a, b in code)), key=lambda m: m.start())
    return with_links(line, links, lambda m: renamed(corpus, path, m, old, new))


def relink(corpus, old, new):
    """({path: bytes} of every note whose links change once `old` is at `new`, keyed by where it is now,
    [{from, line, old, new}] of those lines)."""
    files, changes = {}, []
    for path in sorted(corpus.notes):
        found = links_in(corpus, path, lambda status, hits: path == old or leads_to(old)(status, hits))
        lines = corpus.snapshot.read(path).decode("utf-8").splitlines(keepends=True) if found else []
        for number, line, matches in found:
            after = with_links(line, matches, lambda m: renamed(corpus, path, m, old, new))
            if after != line:
                lines[number - 1] = after + lines[number - 1][len(line):]
                changes.append({"from": path, "line": number, "old": line, "new": after})
                files[path] = "".join(lines).encode("utf-8")
    return files, changes


def broken_by_move(root, note, old, new):
    """The note's relative links to files that are no note, which its new folder would break."""
    def reaches(folder, target):
        return any((root / os.path.normpath(os.path.join(str(base), target))).is_file() for base in (folder, "."))

    found = []
    for _, line in K.prose_lines(note.lines):
        for match in FILE_LINK.finditer(line):
            target = unquote(match[1].partition("#")[0])
            if target and not EXTERNAL.match(match[1]) and not target.endswith(".md") \
                    and reaches(PurePosixPath(old).parent, target) and not reaches(PurePosixPath(new).parent, target):
                found.append(match[1])
    return found
