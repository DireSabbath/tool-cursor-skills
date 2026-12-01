> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

两个用于操作 GitHub 的 Cursor skill，适用于常规 git 通道受阻或无需完整克隆的场景。两者都不走 git 传输，而是直接调用 GitHub REST API。

| Skill | 目录 | 作用 |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | 当 `git push` 到 `github.com:443` 失败时，通过 API 创建仓库并推送文件 |
| Partial download | [`partial-download/`](partial-download/) | 下载单个文件、某个子目录或一组稀疏路径，无需克隆 |

## 用法

每个 skill 自成一体：`SKILL.md` 说明 agent 应在何时使用它，`reference.md` 记录 API 调用与限制，`scripts/` 存放可直接运行的辅助脚本。

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## 说明

- 两个 skill 都需要具备 `repo` 权限的 token。
- API 通道有速率限制（认证用户每小时 5,000 次请求）；`reference.md` 说明了如何续传大文件传输。
- 本仓库合并了此前两个独立的 skill 仓库。

## 许可证

MIT，详见各 skill 的 `LICENSE`。
