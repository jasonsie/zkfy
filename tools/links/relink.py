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

RELATIVE = re.compile(r"(?<![\w./])\.{1,2}/")
EXTERNAL = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:|#")
# A Markdown link from the end of its label on, embeds included: in more forms than K.MDLINK takes, since a rename
# must miss none. The label itself may hold brackets and links.
FILE_LINK = re.compile(r"\]\(<?([^\s<>()]+|(?<=<)[^<>\n]+)>?(?:\s+(?:\"[^\"\n]*\"|'[^'\n]*'))?\)")


def link_target(match):
    """The target a wiki or Markdown link's match names, anchor included."""
    return match[1].partition("|")[0].strip() if match[0].endswith("]]") else unquote(match[1])


def leads_to(note):
    return lambda status, hits: hits == [note] and status in ("ok", "anchor")


def leading(corpus, target, path):
    """(status, hits) as corpus.resolve gives them, and for a target it does not know, the notes that Obsidian finds:
    by a path relative to the note at `path`, or by the end of a path."""
    status, hits = corpus.resolve(target, path)
    name = unquote(target).rstrip("\\").partition("#")[0].strip()
    relative = name.startswith(".") and status == "outside"  # knowledge.py takes any `./` or `../` for outside
    if not name or not (relative or status == "unresolved"):
        return status, hits
    name = (name if name.casefold().endswith(".md") else name + ".md").casefold()
    beside = os.path.normpath(os.path.join(str(PurePosixPath(path).parent), name)).casefold()
    ending = "/" + os.path.normpath(name)
    hits = [p for p in corpus.notes if p.casefold() == beside]
    if not hits and not relative:
        hits = sorted(p for p in corpus.notes if p.casefold().endswith(ending))
    return ("ok" if len(hits) == 1 else "ambiguous" if hits else status), hits


def links_in(corpus, path, wanted, lead=None, mdlink=K.MDLINK):
    """[(line number, line, its links that `wanted(status, hits)` takes)]: prose and frontmatter, code left out.
    `lead(target, path)` says where a link leads, corpus.resolve when it is left out."""
    lead = lead or corpus.resolve
    note, lines = corpus.notes[path], corpus.snapshot.read(path).decode("utf-8").splitlines()
    first = note.lines[0][0] if note.lines else len(lines) + 1
    prose = {number for number, _ in K.prose_lines(note.lines)}
    found = []
    for number, line in enumerate(lines, 1):
        if number >= first and number not in prose:
            continue
        code = K.inline_code_spans(line) if number >= first else []
        patterns = (K.WIKI, mdlink) if number >= first else (K.WIKI,)
        links = [m for pattern in patterns for m in pattern.finditer(line)
                 if not any(a <= m.start() < b for a, b in code) and wanted(*lead(link_target(m), path))]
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
        if not written or leading(corpus, written, path)[1] != [old]:
            return match[0]
        stem = written[:-3] if written.endswith(".md") else written
        by_path = stem.casefold() == old[:-3].casefold() or corpus.resolve(written, path)[0] in ("unresolved", "outside")
        if "/" in stem and by_path:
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
    hits = leading(corpus, written, path)[1]
    if len(hits) != 1:
        return match[0]
    if hits == [old]:
        destination = new
    elif path == old and leading(corpus, written, new)[1] != hits:  # relative to the folder the note leaves
        destination = hits[0]
    else:
        return match[0]
    destination = destination if written.endswith(".md") else destination[:-3]
    start, end = match.start(1) - match.start(), match.end(1) - match.start()
    if match[0][start - 1] == "<" and match[0][end:end + 1] == ">":  # the vault's lint cannot read them, and quote() needs none
        start, end = start - 1, end + 1
    return match[0][:start] + quote(destination, safe="/") + hashmark + anchor + match[0][end:]


def renamed_line(corpus, path, line, old, new):
    """One line that is not in the corpus yet (a line a run proposes), as it reads once `old` is at `new`."""
    code = K.inline_code_spans(line)
    links = sorted((m for pattern in (K.WIKI, FILE_LINK) for m in pattern.finditer(line)
                    if not any(a <= m.start() < b for a, b in code)), key=lambda m: m.start())
    return with_links(line, links, lambda m: renamed(corpus, path, m, old, new))


def relink(corpus, old, new):
    """({path: bytes} of every note whose links change once `old` is at `new`, keyed by where it is now,
    [{from, line, old, new}] of those lines)."""
    files, changes = {}, []
    for path in sorted(corpus.notes):
        found = links_in(corpus, path, lambda status, hits: path == old or leads_to(old)(status, hits),
                         lambda target, source: leading(corpus, target, source), FILE_LINK)
        lines = corpus.snapshot.read(path).decode("utf-8").splitlines(keepends=True) if found else []
        for number, line, matches in found:
            after = with_links(line, matches, lambda m: renamed(corpus, path, m, old, new))
            if after != line:
                lines[number - 1] = after + lines[number - 1][len(line):]
                changes.append({"from": path, "line": number, "old": line, "new": after})
                files[path] = "".join(lines).encode("utf-8")
    return files, changes


def misled(before, after, old, new):
    """[{from, line, link}] of the links that lead to other notes in `after`, the vault with the rename and its
    rewritten links in it, than in `before`: what a rename must not leave behind. A link that led nowhere may
    wait for the new name."""
    def places(corpus, path):
        return [(number, link_target(m), leading(corpus, link_target(m), path)[1])
                for number, _, matches in links_in(corpus, path, lambda status, hits: True, mdlink=FILE_LINK) for m in matches]

    found = []
    for path in sorted(before.notes):
        then = places(after, new if path == old else path)
        for (number, link, hits), (_, _, now) in zip(places(before, path), then):
            if hits and sorted(new if hit == old else hit for hit in hits) != sorted(now):
                found.append({"from": path, "line": number, "link": link})
    return found


def left(after, old, new):
    """[{from, line, text}] of the lines in `after` that still name the note as it was, code and labels included, and
    of the note's own lines with a relative path when its folder changed. No rule here reads every way to write a link, so the person looks at these."""
    def named(path):
        return [path, quote(path, safe="/"), path[:-3], quote(path[:-3], safe="/")]

    stem, new_stem = PurePosixPath(old).stem, PurePosixPath(new).stem
    moved = PurePosixPath(old).parent != PurePosixPath(new).parent
    ours = [*named(new), *([new_stem] if new_stem != stem else [])]
    drop = re.compile("|".join(rf"(?<![\w-]){re.escape(name)}(?![\w-])" for name in ours), re.I)
    stems = "|".join(re.escape(name) for name in dict.fromkeys((stem, quote(stem))))
    # A bare name still leads to a note that only moved; a path or a filename does not.
    still = re.compile(rf"(?<![\w-])(?:{stems})(?![\w-])" if new_stem != stem else rf"/(?:{stems})(?![\w-])|(?<![\w-])(?:{stems})\.md", re.I)
    return [{"from": path, "line": number, "text": line} for path in sorted(after.notes)
            for number, line in enumerate(after.snapshot.read(path).decode("utf-8").splitlines(), 1)
            if still.search(drop.sub("", line)) or path == new and moved and RELATIVE.search(line)]


def broken_by_move(root, corpus, old, new):
    """The note's relative links to files that are no eligible note, which its new folder would break."""
    def reaches(folder, target):
        return any((root / os.path.normpath(os.path.join(str(base), target))).is_file() for base in (folder, "."))

    found = []
    for _, line in K.prose_lines(corpus.notes[old].lines):
        for match in FILE_LINK.finditer(line):
            target = unquote(match[1].partition("#")[0])
            if target and not EXTERNAL.match(match[1]) and not leading(corpus, target, old)[1] \
                    and reaches(PurePosixPath(old).parent, target) and not reaches(PurePosixPath(new).parent, target):
                found.append(match[1])
    return found
