# Question source

A question to answer from the vault's own notes. The capture is that answer.

Shared rules, names and deliverables: `<zkfy-root>/sources/capture.md`. Only the vault's notes are read. No web search, no general knowledge. A note that `NL pending` lists has not been approved yet: leave it out.

`KNOW read "<path>"` shows a whole note with its frontmatter. `--heading` takes the heading's words without the `#` marks.

## 1. An existing answer

`KNOW search "<question terms>" --limit 5`

Read the best results. One with `Type: permanent` in its frontmatter is an earlier answer. Does it answer this question?

- Yes: show it, with its name, its `Date` and its abstract. Offer two ways: use it and stop here, or answer afresh. Wait for the user's choice. If the user uses it, nothing is captured: the run ends here.
- No, or no such note: go on.

Done when the user has chosen, or there was no match.

## 2. Gather

`KNOW search "<question terms>" --limit 10`

Read the promising results: `KNOW read "<path>" --heading "Definition"`.

Done when the notes that bear on the question are read. None bear on it: stop. Tell the user the vault has no answer. Write nothing.

## 3. Answer

Answer from those notes only.

- Each claim is linked to the note it comes from, as `[[Note-Name]]`.
- A claim no note supports is left out.
- The answer is dense and clear. It may compare, contrast and connect notes.

Show the answer to the user. Too broad to answer: ask the user to narrow the question.

Done when every claim carries a link to a note that was read.

## 4. Write `<C>`

Path: `raw/src-<kebab-title>.md`, from a short title of the question. Write the answer with a quoted heredoc through the shell, not a file tool.

Done when `<C>` exists and holds the answer.

## 5. Facts

- `title`: the short title of the question
- `url`, `author`, `published`: none
- `type`: `permanent`
- `owner`: `run`
- `<A>`: none

Done when the facts are listed and `<C>` is tracked as `capture.md` says.
