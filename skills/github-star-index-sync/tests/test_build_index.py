from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).parents[1] / "scripts" / "build_index.py"
SPEC = importlib.util.spec_from_file_location("build_index", SCRIPT)
build_index = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = build_index
SPEC.loader.exec_module(build_index)


class BuildIndexTests(unittest.TestCase):
    def test_old_cli_defaults_to_prepare(self) -> None:
        args = build_index.parse_args(["--vault", "/tmp/vault"])
        self.assertEqual(args.command, "prepare")
        self.assertFalse(args.regroup)

    def test_configure_and_load_default_vault(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vault = root / "vault"
            (vault / "github-star").mkdir(parents=True)
            config_path = root / "config.json"
            with mock.patch.dict(
                os.environ,
                {build_index.CONFIG_ENV: str(config_path)},
                clear=False,
            ):
                args = build_index.parse_args(
                    ["configure", "--vault", str(vault)]
                )
                self.assertEqual(build_index.configure(args), 0)
                runtime = build_index.apply_runtime_config(
                    build_index.parse_args(["prepare"])
                )
            self.assertEqual(runtime.vault, str(vault.resolve()))
            self.assertEqual(runtime.source, "github-star")
            self.assertEqual(runtime.output, "GitHub Star 索引.md")
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertNotIn("token", saved)

    def test_explicit_runtime_values_override_config(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            configured = root / "configured"
            explicit = root / "explicit"
            (configured / "github-star").mkdir(parents=True)
            (explicit / "custom-source").mkdir(parents=True)
            config_path = root / "config.json"
            config = {
                "schema_version": build_index.CONFIG_SCHEMA_VERSION,
                "vault": str(configured),
                "source": "github-star",
                "output": "Configured.md",
                "state": build_index.DEFAULT_STATE,
                "pending": build_index.DEFAULT_PENDING,
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            with mock.patch.dict(
                os.environ,
                {build_index.CONFIG_ENV: str(config_path)},
                clear=False,
            ):
                runtime = build_index.apply_runtime_config(
                    build_index.parse_args(
                        [
                            "prepare",
                            "--vault",
                            str(explicit),
                            "--source",
                            "custom-source",
                            "--output",
                            "Explicit.md",
                        ]
                    )
                )
            self.assertEqual(runtime.vault, str(explicit.resolve()))
            self.assertEqual(runtime.source, "custom-source")
            self.assertEqual(runtime.output, "Explicit.md")

    def test_missing_config_without_vault_is_clear(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "missing.json"
            with mock.patch.dict(
                os.environ,
                {build_index.CONFIG_ENV: str(config_path)},
                clear=False,
            ):
                with self.assertRaisesRegex(FileNotFoundError, "configure --vault"):
                    build_index.apply_runtime_config(
                        build_index.parse_args(["prepare"])
                    )

    def test_configure_rejects_invalid_vault(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.json"
            with mock.patch.dict(
                os.environ,
                {build_index.CONFIG_ENV: str(config_path)},
                clear=False,
            ):
                args = build_index.parse_args(
                    ["configure", "--vault", str(Path(directory) / "missing")]
                )
                with self.assertRaisesRegex(FileNotFoundError, "vault 目录不存在"):
                    build_index.configure(args)
            self.assertFalse(config_path.exists())

    def test_frontmatter_supports_lists_colons_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            note = Path(directory) / "repo.md"
            note.write_text(
                "---\r\n"
                "aliases:\r\n"
                "  - Demo\r\n"
                "tags: ['github/topic/cli', 'type/github-star']\r\n"
                "description: Tool: with details\r\n"
                "url: https://github.com/acme/demo\r\n"
                "---\r\n",
                encoding="utf-8",
            )
            data = build_index.parse_frontmatter(note)
        self.assertEqual(data["aliases"], ["Demo"])
        self.assertEqual(data["tags"], ["github/topic/cli", "type/github-star"])
        self.assertEqual(data["description"], "Tool: with details")

    def test_duplicate_repository_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            source = vault / "github-star"
            source.mkdir()
            body = (
                "---\n"
                "aliases:\n  - Demo\n"
                "url: https://github.com/acme/demo\n"
                "---\n"
            )
            (source / "one.md").write_text(body, encoding="utf-8")
            (source / "two.md").write_text(body, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "重复仓库"):
                build_index.load_projects(vault, "github-star")

    def test_readme_cleaning_keeps_features_and_drops_noise(self) -> None:
        readme = """
# Demo
[![build](https://shields.io/x)](https://example.com)

Demo converts documents into structured data for AI workflows.

## Features
- Extracts tables and formulas.
- Exports Markdown and JSON.

## Installation
pip install demo
"""
        evidence, digest = build_index.clean_readme(readme)
        self.assertIn("converts documents", evidence)
        self.assertIn("Extracts tables", evidence)
        self.assertNotIn("pip install", evidence)
        self.assertNotIn("shields.io", evidence)
        self.assertEqual(len(digest), 64)

    def test_source_fingerprint_ignores_topic_order(self) -> None:
        first = {
            "repo_description": "Demo",
            "topics": ["cli", "tool"],
            "readme_digest": "abc",
            "local_description": "",
        }
        second = {**first, "topics": ["tool", "cli"]}
        self.assertEqual(
            build_index.source_fingerprint(first),
            build_index.source_fingerprint(second),
        )

    def test_owner_normalization_uses_api_fields_and_safe_fallbacks(self) -> None:
        self.assertEqual(
            build_index.normalize_owner(
                {
                    "login": "acme",
                    "type": "Organization",
                    "html_url": "https://github.com/acme",
                },
                "fallback",
            ),
            {
                "login": "acme",
                "type": "Organization",
                "url": "https://github.com/acme",
            },
        )
        self.assertEqual(
            build_index.normalize_owner(
                {"login": "acme", "type": "Enterprise", "url": "javascript:bad"},
                "fallback",
            ),
            {
                "login": "acme",
                "type": "",
                "url": "https://github.com/acme",
            },
        )

    def test_markdown_shape_groups_sorting_and_stars(self) -> None:
        state = {
            "updated_at": "2026-06-28 12:00:00 Asia/Shanghai",
            "categories": [
                {"id": "tools", "name": "开发工具", "description": "工具", "order": 0}
            ],
            "groups": [
                {
                    "id": "terminal-tools",
                    "category_id": "tools",
                    "name": "终端工具",
                    "description": "终端效率工具",
                    "order": 0,
                }
            ],
            "projects": {
                "acme/z": {
                    "title": "Zulu",
                    "repo": "acme/z",
                    "url": "https://github.com/acme/z",
                    "note_path": "github-star/z.md",
                    "positioning": "通过终端自动化处理重复开发任务。",
                    "highlight": "支持批量任务编排",
                    "scenario": "需要自动执行终端任务时",
                    "keywords": ["终端自动化", "任务编排", "开发效率"],
                    "stars": 950,
                    "category_id": "tools",
                    "group_id": "terminal-tools",
                },
                "acme/a": {
                    "title": "Alpha",
                    "repo": "acme/a",
                    "url": "https://github.com/acme/a",
                    "note_path": "github-star/a.md",
                    "positioning": "通过会话管理减少终端上下文切换。",
                    "highlight": "可恢复多终端会话",
                    "scenario": "需要管理多个终端会话时",
                    "keywords": ["终端会话", "会话恢复", "开发效率"],
                    "stars": 12_345,
                    "owner": {
                        "login": "acme",
                        "type": "Organization",
                        "url": "https://github.com/acme",
                    },
                    "category_id": "tools",
                    "group_id": "terminal-tools",
                },
            },
        }
        markdown = build_index.render_markdown(state)
        self.assertTrue(markdown.startswith("---\ncssclasses:\n  - github-star-index\n---\n"))
        self.assertLess(markdown.index("📦 项目｜Alpha"), markdown.index("📦 项目｜Zulu"))
        self.assertIn("## 🗂 分类｜开发工具（2）", markdown)
        self.assertIn("### ◼ 用途组｜终端工具（2）", markdown)
        self.assertIn("#### 📦 项目｜Alpha · ★ 12.3k", markdown)
        self.assertIn(
            "- **拥有者：** [acme](https://github.com/acme)（组织）",
            markdown,
        )
        self.assertIn(
            "- **链接：** [[github-star/a.md|打开笔记]] · "
            "[acme/a](https://github.com/acme/a)",
            markdown,
        )
        self.assertIn("- **定位：** 通过会话管理减少终端上下文切换。", markdown)
        self.assertIn("- **特点：** 可恢复多终端会话", markdown)
        self.assertIn("- **适用场景：** 需要管理多个终端会话时", markdown)
        self.assertIn("- **关键词：** 终端会话、会话恢复、开发效率", markdown)
        self.assertIn("Codex：`$github-star-index-sync`", markdown)
        self.assertIn("Claude Code：`/github-star-index-sync`", markdown)

    def test_summary_length_is_enforced(self) -> None:
        with self.assertRaisesRegex(ValueError, "超过65字"):
            build_index.validate_summary_text("用" * 66, "项目定位", 65)
        with self.assertRaisesRegex(ValueError, "超过30字"):
            build_index.validate_summary_text("特" * 31, "核心特点", 30)
        with self.assertRaisesRegex(ValueError, "超过25字"):
            build_index.validate_summary_text("场" * 26, "适用场景", 25)

    def test_keywords_count_length_and_uniqueness_are_enforced(self) -> None:
        with self.assertRaisesRegex(ValueError, "3～5"):
            build_index.validate_keywords(["一个", "两个"], "acme/demo")
        with self.assertRaisesRegex(ValueError, "超过12字"):
            build_index.validate_keywords(
                ["一" * 13, "关键词二", "关键词三"], "acme/demo"
            )
        with self.assertRaisesRegex(ValueError, "不能重复"):
            build_index.validate_keywords(
                ["重复", "重复", "关键词三"], "acme/demo"
            )

    def test_taxonomy_change_requires_explicit_approval(self) -> None:
        pending = {
            "mode": "incremental",
            "categories": [
                {"id": "tools", "name": "开发工具", "description": "开发工具", "order": 0}
            ],
            "groups": [
                {
                    "id": "terminal",
                    "category_id": "tools",
                    "name": "终端工具",
                    "description": "终端工具",
                    "order": 0,
                }
            ],
            "projects": [
                {
                    "key": "acme/demo",
                    "category_locked": True,
                    "existing_category_id": "tools",
                    "group_locked": True,
                    "existing_group_id": "terminal",
                    "readme_evidence": "Demo manages terminal sessions.",
                    "available_source_basis": "readme",
                }
            ],
        }
        updates = {
            "categories": [
                {"id": "tools", "name": "开发工具", "description": "开发工具"},
                {"id": "other", "name": "其他", "description": "其他项目"},
            ],
            "groups": [
                {
                    "id": "terminal",
                    "category_id": "tools",
                    "name": "终端工具",
                    "description": "终端工具",
                },
                {
                    "id": "other-tools",
                    "category_id": "other",
                    "name": "其他工具",
                    "description": "其他项目",
                },
            ],
            "projects": [
                {
                    "key": "acme/demo",
                    "category_id": "other",
                    "group_id": "other-tools",
                    "positioning": "通过终端会话管理减少重复操作。",
                    "highlight": "支持会话恢复",
                    "scenario": "管理多个终端会话时",
                    "keywords": ["终端会话", "会话恢复", "开发效率"],
                    "source_basis": {
                        "positioning": "readme",
                        "highlight": "readme",
                        "scenario": "readme",
                    },
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "--approve-taxonomy"):
            build_index.validate_updates(pending, updates)
        _, _, submitted, changed = build_index.validate_updates(
            pending, updates, approve_taxonomy=True
        )
        self.assertTrue(changed)
        self.assertEqual(submitted["acme/demo"]["category_id"], "other")

    def test_unchanged_taxonomy_does_not_require_approval(self) -> None:
        pending = {
            "mode": "incremental",
            "categories": [
                {"id": "tools", "name": "开发工具", "description": "开发工具", "order": 0}
            ],
            "groups": [
                {
                    "id": "terminal",
                    "category_id": "tools",
                    "name": "终端工具",
                    "description": "终端工具",
                    "order": 0,
                }
            ],
            "projects": [
                {
                    "key": "acme/demo",
                    "category_locked": True,
                    "existing_category_id": "tools",
                    "group_locked": True,
                    "existing_group_id": "terminal",
                    "readme_evidence": "Demo manages terminal sessions.",
                }
            ],
        }
        updates = {
            "categories": [
                {"id": "tools", "name": "开发工具", "description": "开发工具"}
            ],
            "groups": [
                {
                    "id": "terminal",
                    "category_id": "tools",
                    "name": "终端工具",
                    "description": "终端工具",
                }
            ],
            "projects": [
                {
                    "key": "acme/demo",
                    "category_id": "tools",
                    "group_id": "terminal",
                    "positioning": "通过终端会话管理减少重复操作。",
                    "highlight": "支持会话恢复",
                    "scenario": "管理多个终端会话时",
                    "keywords": ["终端会话", "会话恢复", "开发效率"],
                    "source_basis": {
                        "positioning": "readme",
                        "highlight": "readme",
                        "scenario": "readme",
                    },
                }
            ],
        }
        _, _, _, changed = build_index.validate_updates(pending, updates)
        self.assertFalse(changed)

    def test_insufficient_source_requires_explicit_marker(self) -> None:
        pending = {
            "mode": "regroup",
            "categories": [],
            "groups": [],
            "projects": [
                {
                    "key": "acme/unknown",
                    "category_locked": False,
                    "existing_category_id": "",
                    "group_locked": False,
                    "existing_group_id": "",
                    "available_source_basis": "insufficient",
                }
            ],
        }
        updates = {
            "categories": [
                {"id": "other", "name": "其他项目", "description": "暂时无法归类的项目"}
            ],
            "groups": [
                {
                    "id": "unknown",
                    "category_id": "other",
                    "name": "待确认",
                    "description": "用途尚待确认的项目",
                }
            ],
            "projects": [
                {
                    "key": "acme/unknown",
                    "category_id": "other",
                    "group_id": "unknown",
                    "positioning": "这是一个开发工具。",
                    "highlight": build_index.HIGHLIGHT_UNKNOWN,
                    "scenario": build_index.SCENARIO_UNKNOWN,
                    "keywords": ["用途待确认", "信息不足", "项目待核实"],
                    "source_basis": {
                        "positioning": "insufficient",
                        "highlight": "insufficient",
                        "scenario": "insufficient",
                    },
                }
            ],
        }
        with self.assertRaisesRegex(ValueError, "项目定位无法确认"):
            build_index.validate_updates(pending, updates, approve_taxonomy=True)

    def test_one_field_can_be_insufficient_when_readme_exists(self) -> None:
        expected = {
            "readme_evidence": "Demo explains its purpose but no differentiating feature.",
        }
        basis = build_index.validate_source_basis(
            {
                "positioning": "readme",
                "highlight": "insufficient",
                "scenario": "readme",
            },
            expected,
            "acme/demo",
        )
        self.assertEqual(basis["highlight"], "insufficient")

    def test_environment_token_has_priority(self) -> None:
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "env-token"}, clear=False):
            with mock.patch.object(build_index.subprocess, "run") as run:
                self.assertEqual(build_index.get_token(), "env-token")
                run.assert_not_called()

    def test_keychain_token_is_used_without_environment_token(self) -> None:
        result = mock.Mock(returncode=0, stdout="keychain-token\n")
        with mock.patch.dict(
            os.environ, {"GITHUB_TOKEN": "", "USER": "tester"}, clear=False
        ):
            with mock.patch.object(build_index.platform, "system", return_value="Darwin"):
                with mock.patch.object(build_index.shutil, "which", return_value="/usr/bin/security"):
                    with mock.patch.object(build_index.subprocess, "run", return_value=result):
                        self.assertEqual(build_index.get_token(), "keychain-token")

    def test_doctor_is_read_only_and_never_prints_token(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            vault = root / "vault"
            source = vault / "github-star"
            source.mkdir(parents=True)
            (source / "demo.md").write_text("---\nurl: https://github.com/a/b\n---\n")
            config_path = root / "config.json"
            config = {
                "schema_version": build_index.CONFIG_SCHEMA_VERSION,
                "vault": str(vault),
                "source": "github-star",
                "output": build_index.DEFAULT_OUTPUT,
                "state": build_index.DEFAULT_STATE,
                "pending": build_index.DEFAULT_PENDING,
            }
            config_path.write_text(json.dumps(config), encoding="utf-8")
            before = config_path.read_bytes()
            output = io.StringIO()
            with mock.patch.dict(
                os.environ,
                {
                    build_index.CONFIG_ENV: str(config_path),
                    "GITHUB_TOKEN": "never-print-this-token",
                },
                clear=False,
            ):
                with redirect_stdout(output):
                    result = build_index.doctor(build_index.parse_args(["doctor"]))
            self.assertEqual(result, 0)
            self.assertNotIn("never-print-this-token", output.getvalue())
            self.assertIn("GITHUB_TOKEN 环境变量", output.getvalue())
            self.assertIn("索引样式: 未安装", output.getvalue())
            self.assertIn("索引样式启用状态: 未启用", output.getvalue())
            self.assertEqual(before, config_path.read_bytes())

    def test_install_style_preserves_appearance_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            obsidian = vault / ".obsidian"
            obsidian.mkdir()
            appearance_path = obsidian / "appearance.json"
            appearance_path.write_text(
                json.dumps(
                    {
                        "theme": "moonstone",
                        "cssTheme": "Typewriter",
                        "enabledCssSnippets": ["existing"],
                    }
                ),
                encoding="utf-8",
            )
            args = build_index.parse_args(
                ["install-style", "--vault", str(vault)]
            )
            self.assertEqual(build_index.install_style(args), 0)
            first_appearance = appearance_path.read_bytes()
            style_path = obsidian / "snippets" / build_index.STYLE_FILENAME
            first_style = style_path.read_bytes()
            self.assertEqual(build_index.install_style(args), 0)
            self.assertEqual(appearance_path.read_bytes(), first_appearance)
            self.assertEqual(style_path.read_bytes(), first_style)
            appearance = json.loads(first_appearance)
            self.assertEqual(appearance["theme"], "moonstone")
            self.assertEqual(appearance["cssTheme"], "Typewriter")
            self.assertEqual(
                appearance["enabledCssSnippets"],
                ["existing", build_index.STYLE_NAME],
            )

    def test_install_style_requires_existing_obsidian_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            args = build_index.parse_args(
                ["install-style", "--vault", directory]
            )
            with self.assertRaisesRegex(FileNotFoundError, ".obsidian"):
                build_index.install_style(args)

    def test_doctor_reports_installed_and_enabled_style(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            (vault / "github-star").mkdir()
            (vault / ".obsidian").mkdir()
            style_args = build_index.parse_args(
                ["install-style", "--vault", str(vault)]
            )
            build_index.install_style(style_args)
            output = io.StringIO()
            with mock.patch.dict(
                os.environ,
                {"GITHUB_TOKEN": "never-print-this-token"},
                clear=False,
            ):
                with redirect_stdout(output):
                    result = build_index.doctor(
                        build_index.parse_args(["doctor", "--vault", str(vault)])
                    )
            self.assertEqual(result, 0)
            self.assertIn("索引样式: 已安装", output.getvalue())
            self.assertIn("索引样式启用状态: 已启用", output.getvalue())

    def test_css_is_scoped_to_the_index_page(self) -> None:
        css_path = SCRIPT.parents[1] / "assets" / build_index.STYLE_FILENAME
        css = css_path.read_text(encoding="utf-8")
        self.assertIn(".github-star-index", css)
        self.assertNotRegex(css, r"(?m)^h[234](?:\s|,|\{)")

    def test_github_client_handles_etag_304(self) -> None:
        headers = {"ETag": '"cached"'}
        error = urllib.error.HTTPError(
            "https://example.com", 304, "Not Modified", headers, None
        )
        client = build_index.GitHubClient("token", retries=0)
        with mock.patch.object(build_index.urllib.request, "urlopen", side_effect=error):
            status, data, etag = client.request(
                "https://example.com", "application/json", '"cached"'
            )
        self.assertEqual(status, 304)
        self.assertEqual(data, b"")
        self.assertEqual(etag, '"cached"')

    def test_schema_v2_state_loads_without_being_rewritten(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            legacy = {
                "schema_version": build_index.LEGACY_SCHEMA_VERSION,
                "updated_at": "2026-07-24",
                "categories": [],
                "projects": {},
            }
            path.write_text(json.dumps(legacy), encoding="utf-8")
            before = path.read_bytes()
            state = build_index.load_state(path)
            self.assertEqual(state["schema_version"], build_index.LEGACY_SCHEMA_VERSION)
            self.assertEqual(state["groups"], [])
            self.assertEqual(path.read_bytes(), before)

    def test_prepare_schema_v2_creates_migration_pending_without_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            source_dir = vault / "github-star"
            source_dir.mkdir()
            (source_dir / "demo.md").write_text(
                "---\n"
                "aliases:\n  - Demo\n"
                "url: https://github.com/acme/demo\n"
                "stars: 100\n"
                "---\n",
                encoding="utf-8",
            )
            state_path = vault / build_index.DEFAULT_STATE
            state_path.parent.mkdir()
            legacy = {
                "schema_version": build_index.LEGACY_SCHEMA_VERSION,
                "updated_at": "2026-07-24 10:00:00 CST",
                "categories": [
                    {
                        "id": "tools",
                        "name": "开发工具",
                        "description": "开发工具",
                        "order": 0,
                    }
                ],
                "projects": {
                    "acme/demo": {
                        "key": "acme/demo",
                        "repo": "acme/demo",
                        "title": "Demo",
                        "url": "https://github.com/acme/demo",
                        "note_path": "github-star/demo.md",
                        "stars": 100,
                        "category_id": "tools",
                        "purpose": "管理终端会话。",
                        "audience": "开发者",
                        "source": {"fingerprint": "abc"},
                    }
                },
            }
            build_index.atomic_write_json(state_path, legacy)
            output_path = vault / build_index.DEFAULT_OUTPUT
            output_path.write_text("legacy index\n", encoding="utf-8")
            state_before = state_path.read_bytes()
            output_before = output_path.read_bytes()
            fetched_source = {
                "fingerprint": "abc",
                "source_basis": "readme",
                "readme_evidence": "Demo manages terminal sessions.",
                "stars": 101,
            }
            args = build_index.parse_args(["prepare", "--vault", str(vault)])
            with mock.patch.object(build_index, "get_token", return_value="token"):
                with mock.patch.object(
                    build_index,
                    "fetch_project",
                    return_value=("acme/demo", fetched_source, []),
                ):
                    self.assertEqual(build_index.prepare(args), 2)
            pending = json.loads(
                (vault / build_index.DEFAULT_PENDING).read_text(encoding="utf-8")
            )
            self.assertEqual(pending["migration_from"], build_index.LEGACY_SCHEMA_VERSION)
            self.assertEqual(pending["schema_version"], build_index.SCHEMA_VERSION)
            self.assertEqual(len(pending["projects"]), 1)
            self.assertEqual(pending["projects"][0]["existing_category_id"], "tools")
            self.assertEqual(pending["projects"][0]["existing_group_id"], "")
            self.assertEqual(state_path.read_bytes(), state_before)
            self.assertEqual(output_path.read_bytes(), output_before)

    def test_star_only_change_updates_index_without_pending_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            source_dir = vault / "github-star"
            source_dir.mkdir()
            (source_dir / "demo.md").write_text(
                "---\n"
                "aliases:\n  - Demo\n"
                "url: https://github.com/acme/demo\n"
                "stars: 100\n"
                "---\n",
                encoding="utf-8",
            )
            state = {
                "schema_version": build_index.SCHEMA_VERSION,
                "updated_at": "2026-07-24 10:00:00 CST",
                "categories": [
                    {
                        "id": "tools",
                        "name": "开发工具",
                        "description": "开发工具",
                        "order": 0,
                    }
                ],
                "groups": [
                    {
                        "id": "terminal",
                        "category_id": "tools",
                        "name": "终端工具",
                        "description": "终端工具",
                        "order": 0,
                    }
                ],
                "projects": {
                    "acme/demo": {
                        "key": "acme/demo",
                        "repo": "acme/demo",
                        "title": "Demo",
                        "url": "https://github.com/acme/demo",
                        "note_path": "github-star/demo.md",
                        "language": "",
                        "stars": 100,
                        "category_id": "tools",
                        "group_id": "terminal",
                        "positioning": "通过会话管理减少终端上下文切换。",
                        "highlight": "支持会话恢复",
                        "scenario": "需要管理多个终端会话时",
                        "keywords": ["终端会话", "会话恢复", "开发效率"],
                        "source_basis": {
                            "positioning": "readme",
                            "highlight": "readme",
                            "scenario": "readme",
                        },
                        "source": {"fingerprint": "abc"},
                    }
                },
                "taxonomy_review_fingerprint": "review",
            }
            state_path = vault / build_index.DEFAULT_STATE
            state_path.parent.mkdir()
            build_index.atomic_write_json(state_path, state)
            output_path = vault / build_index.DEFAULT_OUTPUT
            build_index.atomic_write_text(output_path, build_index.render_markdown(state))
            fetched_source = {
                "fingerprint": "abc",
                "source_basis": "readme",
                "readme_evidence": "Demo manages terminal sessions.",
                "stars": 200,
            }
            args = build_index.parse_args(["prepare", "--vault", str(vault)])
            with mock.patch.object(build_index, "get_token", return_value="token"):
                with mock.patch.object(
                    build_index,
                    "fetch_project",
                    return_value=("acme/demo", fetched_source, []),
                ):
                    self.assertEqual(build_index.prepare(args), 0)
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["projects"]["acme/demo"]["stars"], 200)
            self.assertFalse((vault / build_index.DEFAULT_PENDING).exists())
            self.assertIn(
                "#### 📦 项目｜Demo · ★ 200",
                output_path.read_text(encoding="utf-8"),
            )

    def test_owner_only_change_updates_without_pending_summary(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            source_dir = vault / "github-star"
            source_dir.mkdir()
            (source_dir / "demo.md").write_text(
                "---\n"
                "aliases:\n  - Demo\n"
                "url: https://github.com/acme/demo\n"
                "stars: 100\n"
                "---\n",
                encoding="utf-8",
            )
            state = {
                "schema_version": build_index.SCHEMA_VERSION,
                "updated_at": "2026-07-24 10:00:00 CST",
                "categories": [
                    {
                        "id": "tools",
                        "name": "开发工具",
                        "description": "开发工具",
                        "order": 0,
                    }
                ],
                "groups": [
                    {
                        "id": "terminal",
                        "category_id": "tools",
                        "name": "终端工具",
                        "description": "终端工具",
                        "order": 0,
                    }
                ],
                "projects": {
                    "acme/demo": {
                        "key": "acme/demo",
                        "repo": "acme/demo",
                        "title": "Demo",
                        "url": "https://github.com/acme/demo",
                        "note_path": "github-star/demo.md",
                        "language": "",
                        "stars": 100,
                        "owner": {
                            "login": "acme",
                            "type": "User",
                            "url": "https://github.com/acme",
                        },
                        "category_id": "tools",
                        "group_id": "terminal",
                        "positioning": "通过会话管理减少终端上下文切换。",
                        "highlight": "支持会话恢复",
                        "scenario": "需要管理多个终端会话时",
                        "keywords": ["终端会话", "会话恢复", "开发效率"],
                        "source_basis": {
                            "positioning": "readme",
                            "highlight": "readme",
                            "scenario": "readme",
                        },
                        "source": {"fingerprint": "abc"},
                    }
                },
                "taxonomy_review_fingerprint": "review",
            }
            state_path = vault / build_index.DEFAULT_STATE
            state_path.parent.mkdir()
            build_index.atomic_write_json(state_path, state)
            output_path = vault / build_index.DEFAULT_OUTPUT
            build_index.atomic_write_text(output_path, build_index.render_markdown(state))
            fetched_source = {
                "fingerprint": "abc",
                "source_basis": "readme",
                "readme_evidence": "Demo manages terminal sessions.",
                "stars": 100,
                "owner": {
                    "login": "acme",
                    "type": "Organization",
                    "url": "https://github.com/acme",
                },
            }
            args = build_index.parse_args(["prepare", "--vault", str(vault)])
            with mock.patch.object(build_index, "get_token", return_value="token"):
                with mock.patch.object(
                    build_index,
                    "fetch_project",
                    return_value=("acme/demo", fetched_source, []),
                ):
                    self.assertEqual(build_index.prepare(args), 0)
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual(
                saved["projects"]["acme/demo"]["owner"]["type"],
                "Organization",
            )
            self.assertFalse((vault / build_index.DEFAULT_PENDING).exists())
            self.assertIn(
                "[acme](https://github.com/acme)（组织）",
                output_path.read_text(encoding="utf-8"),
            )

    def test_fetch_project_uses_live_stars_without_changing_summary_fingerprint(self) -> None:
        project = build_index.Project(
            note_path=Path("/tmp/demo.md"),
            relative_note_path="github-star/demo.md",
            title="Demo",
            url="https://github.com/acme/demo",
            local_description="Demo tool",
            tags=[],
            language="Python",
            stars=100,
            owner="acme",
            repo="demo",
        )
        previous = {
            "stars": 90,
            "source": {
                "repo_description": "Demo tool",
                "topics": ["cli"],
                "default_branch": "main",
                "repo_etag": "",
                "readme_etag": "",
                "readme_evidence": "Demo manages terminal sessions.",
                "readme_digest": "digest",
            },
        }
        client = mock.Mock()
        client.get_repo.return_value = (
            200,
            {
                "description": "Demo tool",
                "topics": ["cli"],
                "default_branch": "main",
                "stargazers_count": 1234,
                "owner": {
                    "login": "acme",
                    "type": "Organization",
                    "html_url": "https://github.com/acme",
                },
            },
            '"repo"',
        )
        client.get_readme.return_value = (304, "", '"readme"')
        _, source, warnings = build_index.fetch_project(project, previous, client)
        with_different_stars = {**source, "stars": 9999}
        self.assertEqual(source["stars"], 1234)
        self.assertEqual(
            build_index.source_fingerprint(source),
            build_index.source_fingerprint(with_different_stars),
        )
        self.assertEqual(source["owner"]["type"], "Organization")
        client.get_repo.assert_called_once_with("acme", "demo", "")
        self.assertEqual(warnings, [])

    def test_star_formatting(self) -> None:
        self.assertEqual(build_index.format_stars(950), "950")
        self.assertEqual(build_index.format_stars(1_000), "1k")
        self.assertEqual(build_index.format_stars(12_345), "12.3k")
        self.assertEqual(build_index.format_stars(1_250_000), "1.2m")

    def test_finalize_writes_state_and_index_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            vault = Path(directory)
            pending_path = vault / ".github-star-index" / "pending.json"
            updates_path = vault / "updates.json"
            source = {
                "fingerprint": "abc",
                "source_basis": "readme",
                "readme_evidence": "Demo manages terminal sessions.",
            }
            candidate = build_index.empty_state()
            candidate["projects"]["acme/demo"] = {
                "key": "acme/demo",
                "repo": "acme/demo",
                "title": "Demo",
                "url": "https://github.com/acme/demo",
                "note_path": "github-star/demo.md",
                "stars": 1234,
                "source": source,
            }
            pending = {
                "schema_version": build_index.SCHEMA_VERSION,
                "mode": "regroup",
                "vault": str(vault),
                "categories": [],
                "groups": [],
                "projects": [
                    {
                        "key": "acme/demo",
                        "category_locked": False,
                        "existing_category_id": "",
                        "group_locked": False,
                        "existing_group_id": "",
                        "readme_evidence": "Demo manages terminal sessions.",
                        "available_source_basis": "readme",
                    }
                ],
                "candidate_state": candidate,
            }
            updates = {
                "categories": [
                    {"id": "tools", "name": "开发工具", "description": "开发辅助工具"}
                ],
                "groups": [
                    {
                        "id": "terminal",
                        "category_id": "tools",
                        "name": "终端工具",
                        "description": "终端会话和自动化工具",
                    }
                ],
                "projects": [
                    {
                        "key": "acme/demo",
                        "category_id": "tools",
                        "group_id": "terminal",
                        "positioning": "通过会话管理减少终端上下文切换。",
                        "highlight": "支持会话恢复",
                        "scenario": "需要管理多个终端会话时",
                        "keywords": ["终端会话", "会话恢复", "开发效率"],
                        "source_basis": {
                            "positioning": "readme",
                            "highlight": "readme",
                            "scenario": "readme",
                        },
                    }
                ],
            }
            build_index.atomic_write_json(pending_path, pending)
            build_index.atomic_write_json(updates_path, updates)
            args = build_index.parse_args(
                [
                    "finalize",
                    "--vault",
                    str(vault),
                    "--pending",
                    ".github-star-index/pending.json",
                    "--updates",
                    str(updates_path),
                    "--approve-taxonomy",
                ]
            )
            self.assertEqual(build_index.finalize(args), 0)
            self.assertFalse(pending_path.exists())
            self.assertTrue((vault / ".github-star-index" / "state.json").exists())
            rendered = (vault / "GitHub Star 索引.md").read_text()
            self.assertIn("### ◼ 用途组｜终端工具", rendered)
            self.assertIn("#### 📦 项目｜Demo · ★ 1.2k", rendered)
            saved = json.loads(
                (vault / ".github-star-index" / "state.json").read_text()
            )
            self.assertEqual(saved["schema_version"], build_index.SCHEMA_VERSION)
            self.assertNotIn("purpose", saved["projects"]["acme/demo"])
            self.assertNotIn("audience", saved["projects"]["acme/demo"])

    def test_unchanged_render_does_not_rewrite_index(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            state_path = root / "state.json"
            output_path = root / "index.md"
            state = {
                "schema_version": build_index.SCHEMA_VERSION,
                "updated_at": "2026-06-28 10:00:00 Asia/Shanghai",
                "categories": [
                    {"id": "tools", "name": "工具", "description": "工具", "order": 0}
                ],
                "groups": [
                    {
                        "id": "terminal",
                        "category_id": "tools",
                        "name": "终端工具",
                        "description": "终端工具",
                        "order": 0,
                    }
                ],
                "projects": {
                    "acme/demo": {
                        "title": "Demo",
                        "repo": "acme/demo",
                        "url": "https://github.com/acme/demo",
                        "note_path": "github-star/demo.md",
                        "positioning": "通过会话管理减少终端上下文切换。",
                        "highlight": "支持会话恢复",
                        "scenario": "需要管理终端会话时",
                        "keywords": ["终端会话", "会话恢复", "开发效率"],
                        "stars": 1234,
                        "category_id": "tools",
                        "group_id": "terminal",
                    }
                },
            }
            build_index.atomic_write_text(output_path, build_index.render_markdown(state))
            before = output_path.stat().st_mtime_ns
            time.sleep(0.01)
            self.assertFalse(
                build_index.commit_state_and_index(state_path, output_path, state)
            )
            self.assertEqual(before, output_path.stat().st_mtime_ns)


if __name__ == "__main__":
    unittest.main()
