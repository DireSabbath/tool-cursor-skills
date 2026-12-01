> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Cursor Skills

Dois skills do Cursor para trabalhar com o GitHub quando o caminho normal do git está bloqueado ou um clone completo é desnecessário. Ambos usam a API REST do GitHub em vez do transporte git.

| Skill | Diretório | O que faz |
|---|---|---|
| Publish to GitHub | [`publish/`](publish/) | Cria o repositório e envia arquivos pela API quando `git push` para `github.com:443` falha |
| Partial download | [`partial-download/`](partial-download/) | Baixa um único arquivo, um subdiretório ou um conjunto esparso de caminhos sem clonar |

## Uso

Cada skill é autônomo: `SKILL.md` descreve quando o agente deve usá-lo, `reference.md` documenta as chamadas de API e os limites, e `scripts/` guarda os auxiliares executáveis.

```
publish/scripts/          # repository creation and file upload
partial-download/scripts/ # tree listing and blob download
```

## Notas

- Ambos os skills exigem um token com o escopo `repo`.
- O caminho da API tem limite de requisições (5.000 por hora para usuários autenticados); `reference.md` explica como retomar transferências grandes.
- Este repositório une os dois repositórios de skills antes separados.

## Licença

MIT, veja o `LICENSE` de cada skill.
