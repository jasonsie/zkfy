# Notion source

A Notion page, by URL or page id. The capture is the page's text as Notion gives it.

Shared rules, names and deliverables: `<zkfy-root>/sources/capture.md`.

The Notion MCP server has two tools here: `notion-fetch` (reads a page) and `notion-search` (finds one). No other Notion tool is used.

## 1. Connected?

The plugin's `notion` MCP server must be connected, with access to the page.

Not connected: say how to connect once, and stop.

- Open the CLI's list of MCP servers (`/mcp` in Claude Code) and choose `notion`.
- Sign in to Notion in the browser and allow access to the workspace and the page.
- Restart the CLI and run the command again.

Done when `notion-fetch` can be called.

## 2. Find the page

- A URL: the page id is the last 32 characters of its path, after the final `-`.
- A page id: use it.
- A title only: `notion-search` for it. Several hits: ask which one.

Done when one page id is set.

## 3. Read it

Call `notion-fetch` with the URL or the id. Take what it returns as the page.

- Not signed in (401): stop. Say to reconnect the `notion` server and restart the CLI.
- Not found (404): stop. Say to check the URL and that the page is shared with the integration.
- Rate limit (429): wait 5 seconds, try once more, then stop.
- Empty page: stop. Say there is nothing to capture.

Done when the call returns the page's text.

## 4. Write `<C>`

Path: `raw/src-<kebab-title>.md`, 60 characters at most for the title. Write the page's own text as it is, with a quoted heredoc through the shell, not a file tool. Add nothing. Convert nothing.

The tool may wrap the page: `<C>` is then only what stands inside `<content>`, and the properties around it are the facts.
An answer that says it was cut off or left blocks out is a partial capture: stop.

Done when `<C>` exists and holds the whole page.

## 5. Facts

- `url`: the page's canonical URL
- `title`: the page title
- `author`, `published`: only when the page states them (a property such as an author or a date). Else leave them out.
- `type`: `literature`
- `owner`: `run`
- `<A>`: none

Done when the facts are listed and `<C>` is tracked as `capture.md` says.
