# Change Log

## [Unreleased]

## [0.2.0]

- File icon for `.sapi` / `.snaptest` files: the SnapAPI lightning bolt (teal, with light and dark theme variants). It shows with the default Seti and Minimal icon themes; themes such as Material Icon Theme use their own icons.
- Extension icon for the Extensions view
- Highlighting rewritten to cover the whole DSL:
  - Every keyword, including `GRAPHQL`, `OPTIONS`, `TIMEOUT`, `DESC`, `FILE`, `CALL`, `HOOK`, `RUN`, `COOKIE`, and the no-colon forms `SKIP` / `ONLY` / `QUARANTINE` / `CLEAR-COOKIES`
  - `EXPECT` / `WAIT`: check kinds (`status`, `json`, `header Name`, `cookie name`, …), every operator (`>=`, `<`, `same-items`, `each`, `type`, …), `AND` / `OR`, `RETRY … ON … BACKOFF`, `BECAUSE`, `TIMEOUT`, status classes like `2xx`, durations like `500ms`
  - JSONPath with quoted keys, filters and `*` (`$.paths.*.*.responses['422']`)
  - Helper names, parameters and arguments in `HELPER`, `SETUP`, `TEARDOWN`, `RUN`; function names in `HOOK` / `CALL`; assigned names in `SAVE`, `SET`, `CALL`, `HOOK`, `FILE` and `EXAMPLES: FROM … AS name`
  - `${var}` and `${helper()}` inside JSON strings in `BODY`, `DATA`, `GRAPHQL` and JSON `EXAMPLES`
  - Header, cookie, query and `PARAM` names and values; `TAG` names; `true` / `false` / `null`; single-quoted strings
  - `EXAMPLES` CSV tables (column names, quoted cells with `""` escapes, numbers) and JSON rows
  - Unquoted `EXPECT` values such as regexes after `matches`, and JSON literals after `==`
- Fix: an `AUTH` value such as `bearer not-a-token` no longer highlights `token` as a scheme

- Associate `.sapi` as the short suite extension (`.snaptest` still works)
- Reject space-separated keywords (`SUITE SETUP`); only `SUITE-SETUP` / `SUITE-TEARDOWN`
- Drop `STOP-ON-FAILURE` as a keyword (CLI `-x` / `--stop-on-failure` only)
- Highlight and complete `DEPENDS` (named tests run first)
- Add `HELPER` for named setup/teardown procedures (not test cases)

## [0.1.0]

- Treat the extension as a SnapAPI language pack (publisher, snippets, completions, diagnostics)
- Highlight current DSL keywords as line keywords; HTTP methods only as `GET:` / `REQUEST: GET` aliases
- Highlight AUTH schemes, EXPECT check types, `${VAR}`, JSON bodies, URLs, and `//` comments without matching random English words
- Language configuration: `//` comments, bracket auto-close, indentation folding
- Snippets for suite, GET/POST tests, EXPECT, SAVE, AUTH, HEADER, QUERY
- **SnapAPI: Run test at cursor** via `snapapi --name`
- Status bar and SnapAPI output channel for CLI results
- `snapapi.cliPath`, `snapapi.envFile`, and `snapapi.profile` settings
- Resolve `snapapi` from PATH, then the workspace `.venv` (Cursor/VS Code often omit the venv from PATH)
- Diagnostics for FILE, GRAPHQL, EXAMPLES, SKIP, ONLY, QUARANTINE, FOLLOW-REDIRECTS, SUITE-SETUP, WAIT, SET
- Remove Yeoman leftover docs and unused devDependencies

## [0.0.2]

- Highlight HEADERS, SAVE, IMPORT, JSON, HEADER, RETRY, FROM, and `${VAR}`
- Add **SnapAPI: Run current file** command

## [0.0.1]

- Initial release with `.snaptest` syntax highlighting
