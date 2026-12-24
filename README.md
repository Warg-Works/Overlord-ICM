# Overlord ICM

![Overlord banner](banner.png)

Overlord takes a project from an idea to a tested release with Claude Code, OpenCode or Codex. It asks what you want, writes a specification and a roadmap, then builds and tests one module after the other. You approve the steps that matter. The workflow is plain files in your project ([ICM](https://arxiv.org/html/2603.16021v2), Interpretable Context Methodology).

## Install

You need Python 3.10 or newer (3.11 to map Rust code) and one of the three tools.

```
git clone https://github.com/Warg-Works/Overlord-ICM.git
python3 Overlord-ICM/overlord/tooling/update.py --install my-project
```

`my-project` is a new folder or one that has code already. Overlord stays out of your commits, so Git doesn't back up its roadmap and records. Say that you work in a team when it asks, and they are committed with your project.

## Start

| Tool | In the folder of your project |
| --- | --- |
| Claude Code | `claude --agent overlord --effort high` |
| OpenCode | the `overlord` agent |
| Codex | `$overlord` at the start of a prompt |

Then say what you want:

```
Build a page where visitors reserve seats in a small theatre.
```

Overlord asks its questions, shows you each result, and works on something else while it waits for you. You answer:

| Say | When |
| --- | --- |
| `approve requirements` | Requirements are right |
| `approve design` | Specification and roadmap are right |
| `approve decision <id>` | You accept a comparison's result |
| `approve module` | You tried the finished module |
| `resume` | You come back later |
| `next release` | The release is finished and you want more |

`python3 overlord/tooling/work.py status --open` shows how far the project is.

## Update or remove

```
python3 overlord/tooling/work.py update
python3 path/to/Overlord-ICM/overlord/tooling/update.py --uninstall my-project
```

Your code, `docs/` and Overlord's records stay. `--dry-run` previews both.

## More

- [Settings, commands and files](docs/settings.md)
- [Working on Overlord](CONTRIBUTING.md)
- [MIT License](LICENSE)
