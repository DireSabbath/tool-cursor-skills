> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Zwei Cursor-Skills für die Arbeit mit GitHub, wenn der normale git-Weg blockiert ist oder ein vollständiger Klon überflüssig wäre. Beide nutzen nicht den git-Transport, sondern die GitHub-REST-API.

| Skill | Verzeichnis | Funktion |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Legt das Repository an und lädt Dateien über die API hoch, wenn `git push` nach `github.com:443` fehlschlägt |
| Partial download | [`partial-download/`](partial-download/) | Lädt eine einzelne Datei, ein Unterverzeichnis oder eine lose Auswahl von Pfaden herunter, ohne zu klonen |

## Verwendung

Jeder Skill ist eigenständig: `SKILL.md` beschreibt, wann der Agent ihn einsetzen soll, `reference.md` dokumentiert die API-Aufrufe und Grenzen, und `scripts/` enthält die ausführbaren Hilfsskripte.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Hinweise

- Beide Skills benötigen ein Token mit dem Scope `repo`.
- Der API-Weg ist ratenbegrenzt (5.000 Anfragen pro Stunde für authentifizierte Nutzer); `reference.md` erklärt, wie große Übertragungen fortgesetzt werden.
- Dieses Repository führt die beiden zuvor getrennten Skill-Repositories zusammen.

## Lizenz

MIT, siehe `LICENSE` des jeweiligen Skills.
