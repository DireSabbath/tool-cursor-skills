> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

일반 git 경로가 막혔거나 전체 클론이 필요 없을 때 GitHub를 다루기 위한 두 개의 Cursor 스킬입니다. 둘 다 git 전송 대신 GitHub REST API를 사용합니다.

| 스킬 | 디렉터리 | 역할 |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | `github.com:443`으로의 `git push`가 실패할 때 API로 저장소를 만들고 파일을 올린다 |
| Partial download | [`partial-download/`](partial-download/) | 클론 없이 단일 파일, 하위 디렉터리 또는 일부 경로만 내려받는다 |

## 사용법

각 스킬은 독립적입니다. `SKILL.md`는 에이전트가 언제 사용해야 하는지 설명하고, `reference.md`는 API 호출과 제한을 기록하며, `scripts/`에는 바로 실행할 수 있는 보조 스크립트가 들어 있습니다.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## 참고

- 두 스킬 모두 `repo` 범위의 토큰이 필요합니다.
- API 경로에는 요청 제한이 있습니다(인증 사용자 기준 시간당 5,000회). `reference.md`에 대용량 전송을 이어받는 방법이 나옵니다.
- 이 저장소는 이전에 따로 있던 두 스킬 저장소를 합친 것입니다.

## 라이선스

MIT. 각 스킬의 `LICENSE`를 참고하세요.
