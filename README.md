> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Two Cursor skills for working with GitHub when the normal git path is blocked or a full clone is unnecessary. Both drive the GitHub REST API instead of git transport.

| Skill | Directory | What it does |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Creates the repository and pushes files through the API when `git push` to `github.com:443` fails |
| Partial download | [`partial-download/`](partial-download/) | Downloads a single file, a subdirectory, or a sparse set of paths without cloning |

## Usage

Each skill is self-contained: `SKILL.md` describes when the agent should use it, `reference.md` documents the API calls and limits, and `scripts/` holds the runnable helpers.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Notes

- Both skills require a token with the `repo` scope.
- The API path is rate-limited (5,000 requests/hour for authenticated users); `reference.md` explains how to resume large transfers.
- This repository merges the two previously separate skill repositories.

## License

MIT, see each skill's `LICENSE`.
