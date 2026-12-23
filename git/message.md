# The commit message of a landing

A landing refuses a message in another form (the `small-commits` rules). The calling skill gives the
outcome and what stands after `Why:`, `Scope:` and `Verified:`.

```text
docs(<folder scope>): <outcome>

Why: <the reason, in the user's terms>
Scope: <what changed, and where>
Verified: <the skill's own check>; ratchet hook and catalog check at commit
Large-commit: <the reason, only when the gate showed over_limit>
Co-Authored-By: <the CLI's own co-author line, if it adds one>
```

- The folder scope is the note's top folder without its number prefix (`111.cs` → `cs`).
- The trailers form the message's last paragraph, with no empty line between them.
- Leave out a count that is zero.
