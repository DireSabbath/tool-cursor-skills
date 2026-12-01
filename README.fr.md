> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Deux skills Cursor pour travailler avec GitHub lorsque le chemin git habituel est bloqué ou qu'un clone complet est inutile. Tous deux passent par l'API REST de GitHub au lieu du transport git.

| Skill | Répertoire | Rôle |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Crée le dépôt et pousse les fichiers via l'API lorsque `git push` vers `github.com:443` échoue |
| Partial download | [`partial-download/`](partial-download/) | Télécharge un seul fichier, un sous-répertoire ou un ensemble épars de chemins sans cloner |

## Utilisation

Chaque skill est autonome : `SKILL.md` décrit quand l'agent doit l'utiliser, `reference.md` documente les appels d'API et leurs limites, et `scripts/` contient les assistants exécutables.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Remarques

- Les deux skills exigent un jeton disposant du scope `repo`.
- La voie API est limitée en débit (5 000 requêtes par heure pour les utilisateurs authentifiés) ; `reference.md` explique comment reprendre les gros transferts.
- Ce dépôt fusionne les deux dépôts de skills auparavant séparés.

## Licence

MIT, voir le `LICENSE` de chaque skill.
