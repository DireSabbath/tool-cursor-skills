> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Два навыка Cursor для работы с GitHub, когда обычный путь через git заблокирован или полный клон не нужен. Оба используют GitHub REST API вместо транспорта git.

| Навык | Каталог | Что делает |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Создаёт репозиторий и загружает файлы через API, когда `git push` на `github.com:443` не проходит |
| Partial download | [`partial-download/`](partial-download/) | Скачивает один файл, подкаталог или набор отдельных путей без клонирования |

## Использование

Каждый навык самодостаточен: `SKILL.md` описывает, когда агенту его применять, `reference.md` документирует вызовы API и ограничения, а `scripts/` содержит готовые к запуску вспомогательные скрипты.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Примечания

- Обоим навыкам нужен токен с областью `repo`.
- Путь через API ограничен по частоте (5 000 запросов в час для аутентифицированных пользователей); в `reference.md` описано, как возобновлять большие передачи.
- Этот репозиторий объединяет два ранее раздельных репозитория навыков.

## Лицензия

MIT, см. `LICENSE` в каждом навыке.
