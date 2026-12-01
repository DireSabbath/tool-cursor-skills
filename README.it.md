> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Due skill Cursor per lavorare con GitHub quando la via normale di git è bloccata o un clone completo è inutile. Entrambi usano l'API REST di GitHub invece del trasporto git.

| Skill | Cartella | Cosa fa |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Crea il repository e carica i file tramite l'API quando `git push` verso `github.com:443` fallisce |
| Partial download | [`partial-download/`](partial-download/) | Scarica un singolo file, una sottocartella o un insieme sparso di percorsi senza clonare |

## Uso

Ogni skill è autonomo: `SKILL.md` descrive quando l'agente deve usarlo, `reference.md` documenta le chiamate API e i limiti, `scripts/` contiene gli helper eseguibili.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Note

- Entrambi gli skill richiedono un token con lo scope `repo`.
- La via API ha un limite di richieste (5.000 all'ora per gli utenti autenticati); `reference.md` spiega come riprendere i trasferimenti grandi.
- Questo repository unisce i due repository di skill prima separati.

## Licenza

MIT, vedi il `LICENSE` di ciascuno skill.
