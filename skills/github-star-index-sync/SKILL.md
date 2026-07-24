---
name: github-star-index-sync
description: Incrementally update, migrate, regroup, style, or correct a need-oriented GitHub-star index in an Obsidian vault from `github-star/*.md`. Use in Codex or Claude Code when the user asks to update or rebuild the GitHub Star index, sync starred repositories and owners, improve the index hierarchy, install its Obsidian style, reorganize categories or use-case groups, correct a repository summary, configure the default vault, or diagnose the skill installation. Generate concise evidence-backed Chinese positioning, highlights, scenarios, and search keywords while preserving unconfirmed taxonomy.
---

# GitHub Star Index Sync

Use this skill from Codex as `$github-star-index-sync` or from Claude Code as
`/github-star-index-sync`. Treat `github-star/*.md` as read-only inputs.

Resolve the shared installation for shell commands:

```bash
SKILL_DIR="${CLAUDE_SKILL_DIR:-$HOME/.agents/skills/github-star-index-sync}"
```

## First-Time Setup

Run the bundled installer from the currently loaded skill directory. It installs one shared copy
under `~/.agents/skills/` and creates Codex and Claude Code symlinks.

Configure the default vault once:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" configure --vault "/path/to/obsidian-vault"
python3 "$SKILL_DIR/scripts/build_index.py" install-style
python3 "$SKILL_DIR/scripts/build_index.py" doctor
```

Run `install-style` explicitly after first-time configuration or after the bundled CSS changes.
It installs and enables only the scoped `github-star-index` Obsidian snippet. Do not run it as
part of every `prepare`.

Store the GitHub token in `GITHUB_TOKEN` or the macOS Keychain service
`github-star-index-token`. Never write a token into the skill or its config file.

If Claude Code cannot access a vault outside its working directory, tell the user to run
`/add-dir <vault-path>` and retry. Do not modify Claude Code permissions automatically.

## Update The Index

1. Run `prepare`; configured values are used when flags are omitted:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" prepare
```

2. Exit code `0` with no pending work means the update is complete.
3. Exit code `2` is expected when projects need summarization. Do not treat it as a failure or
   stop the workflow.
4. Read `<vault>/.github-star-index/pending.json`.
5. Create one updates JSON containing every pending project plus the complete category and
   use-case-group lists.
6. If the proposal changes category/group structure or moves an existing project, ask the user
   before finalizing:
   - Codex: use `request_user_input`.
   - Claude Code: use `AskUserQuestion`.
   - Ask at most three independent taxonomy questions per round.
   - Offer concrete choices such as applying the recommendation, keeping the current structure,
     or using a named existing group.
   - If the user has not answered, stop and leave `pending.json` and the old index untouched.
7. Run normal finalize when taxonomy is unchanged:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" finalize \
  --updates /tmp/github-star-index-updates.json
```

8. Only after the user confirms taxonomy changes, run:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" finalize \
  --updates /tmp/github-star-index-updates.json \
  --approve-taxonomy
```

When more than 15 projects are pending, inspect README evidence in batches of 10 to 15 projects,
then merge all results into the single updates JSON before `finalize`.

## Generate Project Updates

For each pending project:

- Read `readme_evidence` first. Use repository description, topics, and local description only as
  supporting or fallback sources.
- Write `positioning` in Chinese, at most 65 characters. State the need or pain point, the
  project's approach, and the resulting output.
- Write `highlight` in Chinese, at most 30 characters. Use one evidence-backed characteristic
  that helps distinguish the project from similar repositories.
- Write `scenario` in Chinese, at most 25 characters. Describe when someone would use it.
- Write three to five unique Chinese `keywords`, each at most 12 characters, using terms the user
  might search for rather than generic labels such as only `AI` or `工具`.
- Provide `source_basis` separately for `positioning`, `highlight`, and `scenario`. Allowed values
  are `readme`, `repo-description`, `local-description`, and `insufficient`.
- When a field lacks evidence, use its exact marker: `项目定位无法确认`, `核心特点无法确认`, or
  `适用场景无法确认`. Do not invent differentiation or a personal reason for starring.
- Prefer an existing category and use-case group for a new project.
- Preserve `existing_category_id` and `existing_group_id` unless the user explicitly confirms a
  move.
- Treat `taxonomy_review_hints` as review prompts, not as permission to change taxonomy.

Use this shape:

```json
{
  "categories": [
    {
      "id": "stable-lowercase-id",
      "name": "分类名称",
      "description": "分类边界说明"
    }
  ],
  "groups": [
    {
      "id": "stable-lowercase-group-id",
      "category_id": "stable-lowercase-id",
      "name": "用途组名称",
      "description": "用途组边界说明"
    }
  ],
  "projects": [
    {
      "key": "owner/repo",
      "category_id": "stable-lowercase-id",
      "group_id": "stable-lowercase-group-id",
      "positioning": "需求、解决方式和产出",
      "highlight": "有证据的辨识度特点",
      "scenario": "适用场景",
      "keywords": ["检索词一", "检索词二", "检索词三"],
      "source_basis": {
        "positioning": "readme",
        "highlight": "readme",
        "scenario": "readme"
      }
    }
  ]
}
```

The rendered index is ordered by category order, group order, and then case-insensitive project
title. Display the repository owner account, owner type when GitHub confirms it, and Star count;
none of these fields control ordering. Treat owner-only or Star-only changes as metadata updates
that do not require AI summarization.

## Review Taxonomy

Structural taxonomy changes include adding, renaming, merging, splitting, deleting, or reordering
categories/groups and moving an existing project. They always require user confirmation.

Review taxonomy when:

- a project cannot accurately fit an existing category or group;
- two or more projects form a coherent missing use-case group;
- the same use case is split across categories;
- a category contains at least 12 projects and appears to contain two distinct clusters of at
  least three projects each;
- README changes materially alter an existing project's positioning; or
- the user explicitly requests `--regroup`.

If the user declines a proposal, finalize with the retained taxonomy so the review fingerprint is
recorded. Do not ask the same unchanged question again.

## Regroup Or Correct

Regroup all projects only when explicitly requested. This unlocks proposal generation, not
approval:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" prepare --regroup
```

Refresh one summary without unlocking its category or group:

```bash
python3 "$SKILL_DIR/scripts/build_index.py" prepare --refresh owner/repo
```

Then create the updates JSON and run `finalize`.

## Required Checks

- Run `doctor` after installation or configuration changes.
- Confirm every source note appears exactly once.
- Confirm every item has an owner account link, Obsidian link, GitHub link, positioning,
  highlight, scenario, three to five keywords, one category, one group, and a Star count.
- Confirm normal updates retain existing categories, groups, their order, and existing project
  placements.
- Confirm an owner-only or Star-only change does not request AI summarization.
- Run `install-style` when the scoped Obsidian hierarchy styling is requested, then run `doctor`
  and confirm that the snippet is installed and enabled.
- Report degraded GitHub or README fetches.
- During schema v2 migration, verify the old state and index remain unchanged until successful
  finalize.
- Never edit individual `github-star/*.md` notes.
