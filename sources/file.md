# File or text source

A text the user gives, or a file on disk. The capture is a copy with its words unchanged.

Shared rules, names and deliverables: `<zkfy-root>/sources/capture.md`.

Not here: converting, reformatting or fixing the content. Headings, tables, code, links and images stay as they are.

## 1. Read the input

- A path that exists: it is a file.
- Anything else: it is text.

Done when the input is a file that exists, or non-empty text. Else stop and say what is missing.

## 2. A file

Only a text file qualifies. A binary file: stop and say so.

- The file is already in `<V>/raw/` and is not named `src-…`: it is the user's capture. `<C>` is that file. `owner` is `user`. Copy nothing.
- Any other file: copy it with `cp "<file>" "<V>/raw/src-<kebab-title>.md"`. The original stays where it is. `owner` is `run`.

Done when `<C>` exists and a `diff` against the original shows no difference (a copy), or `<C>` is the original itself.

## 3. Text

Write the text to `<V>/raw/src-<kebab-title>.md` with a quoted heredoc (`cat > … <<'EOF'`). `owner` is `run`.

Done when `<C>` exists and holds the text as given.

## 4. Name

`<kebab-title>` is the title in kebab-case, 60 characters at most. The title is the first `# Heading`; else the file name without its extension; else the first line of the text.

## 5. Facts

- `title`: the title above.
- `url`, `author`, `published`: only when the text itself states them, for example in its frontmatter. Else leave them out.
- `type`: `literature`
- `<A>`: none

Done when the facts are listed and `<C>` is tracked as `capture.md` says.
