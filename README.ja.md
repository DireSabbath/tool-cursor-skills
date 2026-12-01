> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

通常の git 経路が塞がれているとき、または完全なクローンが不要なときに GitHub を扱うための 2 つの Cursor スキルです。どちらも git トランスポートではなく GitHub REST API を使います。

| スキル | ディレクトリ | 役割 |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | `github.com:443` への `git push` が失敗したときに、API 経由でリポジトリを作成しファイルを送信する |
| Partial download | [`partial-download/`](partial-download/) | クローンせずに単一ファイル、サブディレクトリ、または散在するパスの集合をダウンロードする |

## 使い方

各スキルは独立しています。`SKILL.md` はエージェントがいつ使うべきかを説明し、`reference.md` は API 呼び出しと制限を記録し、`scripts/` には実行可能な補助スクリプトが入っています。

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## 補足

- どちらのスキルも `repo` スコープを持つトークンが必要です。
- API 経路にはレート制限があります（認証済みユーザーは 1 時間あたり 5,000 リクエスト）。`reference.md` に大きな転送を再開する方法が書かれています。
- このリポジトリは、以前は別々だった 2 つのスキルリポジトリを統合したものです。

## ライセンス

MIT。各スキルの `LICENSE` を参照してください。
