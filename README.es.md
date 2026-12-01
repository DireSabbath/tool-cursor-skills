> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Dos skills de Cursor para trabajar con GitHub cuando la vía normal de git está bloqueada o no hace falta un clon completo. Ambos usan la API REST de GitHub en lugar del transporte git.

| Skill | Directorio | Qué hace |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Crea el repositorio y sube los archivos mediante la API cuando `git push` a `github.com:443` falla |
| Partial download | [`partial-download/`](partial-download/) | Descarga un solo archivo, un subdirectorio o un conjunto disperso de rutas sin clonar |

## Uso

Cada skill es autónomo: `SKILL.md` describe cuándo debe usarlo el agente, `reference.md` documenta las llamadas a la API y sus límites, y `scripts/` contiene los ayudantes ejecutables.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Notas

- Ambos skills requieren un token con el permiso `repo`.
- La vía de la API tiene límite de peticiones (5.000 por hora para usuarios autenticados); `reference.md` explica cómo reanudar transferencias grandes.
- Este repositorio fusiona los dos repositorios de skills que antes estaban separados.

## Licencia

MIT, consulte el `LICENSE` de cada skill.
