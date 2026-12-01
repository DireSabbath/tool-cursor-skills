> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

兩個用於操作 GitHub 的 Cursor skill，適用於一般 git 通道受阻或不需要完整複製的場合。兩者都不走 git 傳輸，而是直接呼叫 GitHub REST API。

| Skill | 目錄 | 作用 |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | 當 `git push` 到 `github.com:443` 失敗時，透過 API 建立儲存庫並推送檔案 |
| Partial download | [`partial-download/`](partial-download/) | 下載單一檔案、某個子目錄或一組稀疏路徑，不需複製整個儲存庫 |

## 用法

每個 skill 各自獨立：`SKILL.md` 說明 agent 何時應使用它，`reference.md` 記錄 API 呼叫與限制，`scripts/` 存放可直接執行的輔助腳本。

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## 說明

- 兩個 skill 都需要具備 `repo` 權限的 token。
- API 通道有速率限制（已驗證使用者每小時 5,000 次請求）；`reference.md` 說明了如何續傳大型傳輸。
- 本儲存庫合併了先前兩個獨立的 skill 儲存庫。

## 授權

MIT，詳見各 skill 的 `LICENSE`。
