"""Unit and GUI smoke tests for Quick Floating Notes."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from qfn import anim, config, icons, markdown, storage


class TestConfigAndThemes(unittest.TestCase):
    def tearDown(self) -> None:
        config.apply_theme(config.DEFAULT_THEME)

    def test_all_themes_have_consistent_keys(self) -> None:
        self.assertGreaterEqual(len(config.THEMES), 8)
        expected = set(config.THEMES[config.DEFAULT_THEME]["colors"].keys())  # type: ignore[union-attr]
        for key, entry in config.THEMES.items():
            self.assertEqual(set(entry["colors"].keys()), expected, msg=f"Theme {key} key mismatch")  # type: ignore[union-attr]
            self.assertIn(entry.get("mode"), ("dark", "light"))

    def test_apply_theme_mutates_colors_in_place(self) -> None:
        ref = config.COLORS
        resolved = config.apply_theme("paper")
        self.assertEqual(resolved, "paper")
        self.assertIs(ref, config.COLORS)
        self.assertEqual(config.COLORS["accent"], config.THEMES["paper"]["colors"]["accent"])  # type: ignore[index]
        self.assertEqual(config.theme_mode("paper"), "light")

    def test_unknown_theme_falls_back(self) -> None:
        self.assertEqual(config.apply_theme("nonexistent"), config.DEFAULT_THEME)


class TestIcons(unittest.TestCase):
    def test_ssaa_renders_all_icons(self) -> None:
        for name in icons.SUPPORTED_ICONS:
            img = icons.render_icon_pil(name, 26, "#FFFFFF", "#111115", pill_hex="#272732", active=True)
            self.assertEqual(img.size, (26, 26))
            self.assertEqual(img.mode, "RGBA")


class TestAnimHelpers(unittest.TestCase):
    def test_clamp_lerp_mix(self) -> None:
        self.assertEqual(anim.clamp(-5, 0, 10), 0)
        self.assertEqual(anim.clamp(15, 0, 10), 10)
        self.assertAlmostEqual(anim.lerp(10, 20, 0.25), 12.5)
        self.assertEqual(anim.mix("#000000", "#FFFFFF", 0.0), "#000000")
        self.assertEqual(anim.mix("#000000", "#FFFFFF", 1.0), "#FFFFFF")
        self.assertEqual(anim.mix("bad", "#123456", 0.5), "#123456")

    def test_easings_endpoints(self) -> None:
        for fn in (
            anim.ease_linear,
            anim.ease_out_quad,
            anim.ease_out_cubic,
            anim.ease_out_gentle,
            anim.ease_in_out_cubic,
        ):
            self.assertAlmostEqual(fn(0.0), 0.0)
            self.assertAlmostEqual(fn(1.0), 1.0)


class TestStorage(unittest.TestCase):
    def test_v1_migration_and_clamping(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes_data.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "notes": "Hello legacy",
                        "tasks": ["plain string", {"text": "done item", "done": True}],
                        "settings": {"opacity": 0.1, "tab": "tasks", "size": "large"},
                    }
                ),
                encoding="utf-8",
            )
            store = storage.Store(path=path)
            store.load()
            self.assertEqual(store.notes, "Hello legacy")
            self.assertEqual(len(store.note_pages), 1)
            self.assertEqual(store.note_pages[0]["title"], "Scratch")
            self.assertEqual(store.settings["opacity"], config.MIN_OPACITY)
            self.assertEqual(store.settings["tab"], "tasks")
            self.assertEqual(store.counts(), (1, 2))

    def test_multi_note_crud_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "nested" / "notes_data.json"
            store = storage.Store(path=path)
            store.load()
            store.notes = "Page 1 body"
            p2 = store.add_note("Work", "Page 2 body")
            self.assertEqual(store.active_note["id"], p2["id"])
            self.assertEqual(store.notes, "Page 2 body")
            self.assertTrue(store.rename_note(p2["id"], "Sprint"))
            self.assertEqual(store.active_note["title"], "Sprint")
            self.assertTrue(store.flush())
            self.assertTrue(path.exists())

            reloaded = storage.Store(path=path)
            reloaded.load()
            self.assertEqual(len(reloaded.note_pages), 2)
            self.assertEqual(reloaded.active_note["title"], "Sprint")
            self.assertEqual(reloaded.notes, "Page 2 body")
            self.assertTrue(reloaded.delete_note(p2["id"]))
            # Cannot delete the sole remaining note
            self.assertFalse(reloaded.delete_note(reloaded.active_note["id"]))

    def test_tasks_priority_edit_move_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes_data.json"
            store = storage.Store(path=path)
            t1 = store.add_task("! Urgent fix")
            t2 = store.add_task("Normal task")
            assert t1 is not None and t2 is not None
            self.assertEqual(t1["priority"], 1)
            self.assertEqual(t1["text"], "Urgent fix")
            self.assertEqual(t2["priority"], 0)

            self.assertTrue(store.update_task_text(t2["id"], "Renamed task"))
            self.assertEqual(store.toggle_task_priority(t2["id"]), 1)
            self.assertTrue(store.move_task(t2["id"], 1))
            self.assertEqual(store.tasks[1]["id"], t2["id"])

            store.set_task_done(t1["id"], True)
            md = store.export_markdown()
            self.assertIn("- [x] ! Urgent fix", md)
            self.assertIn("- [ ] ! Renamed task", md)
            self.assertEqual(store.clear_completed(), 1)

    def test_corrupted_json_is_quarantined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes_data.json"
            path.write_text("{not valid json", encoding="utf-8")
            store = storage.Store(path=path)
            store.load()
            self.assertTrue(store.problems)
            backups = list(Path(tmp).glob("notes_data.damaged-*.json"))
            self.assertEqual(len(backups), 1)


class TestMarkdownHelpers(unittest.TestCase):
    def test_parse_spans_headings_inline_and_links(self) -> None:
        sample = "# Title\n**bold** and `*not bold*` https://example.com\n- [x] finished"
        spans = markdown.parse_markdown_spans(sample)
        tags = {s[0] for s in spans}
        self.assertIn("md_h1", tags)
        self.assertIn("md_bold", tags)
        self.assertIn("md_code", tags)
        self.assertIn("md_link", tags)
        self.assertIn("md_check_done", tags)
        # Italic inside backticks must not be tagged as md_italic
        self.assertNotIn("md_italic", tags)

    def test_list_continuation_and_checkbox_toggle(self) -> None:
        self.assertEqual(markdown.next_list_continuation("- [x] done"), ("- [ ] ", False))
        self.assertEqual(markdown.next_list_continuation("  2. item"), ("  3. ", False))
        self.assertEqual(markdown.next_list_continuation("- "), ("", True))
        self.assertEqual(markdown.next_list_continuation("plain text"), (None, False))

        self.assertEqual(markdown.toggle_line_checkbox("buy milk"), "- [ ] buy milk")
        self.assertEqual(markdown.toggle_line_checkbox("- [ ] buy milk"), "- [x] buy milk")
        self.assertEqual(markdown.toggle_line_checkbox("- [x] buy milk"), "- [ ] buy milk")


class TestAppSmoke(unittest.TestCase):
    def test_app_boots_and_exercises_ui_and_animations(self) -> None:
        import time

        with tempfile.TemporaryDirectory() as tmp:
            temp_store_path = Path(tmp) / "notes_data.json"
            with mock.patch("qfn.config.data_file", return_value=temp_store_path), \
                 mock.patch("qfn.storage.data_file", return_value=temp_store_path), \
                 mock.patch("qfn.tray.TrayController.start", return_value=True), \
                 mock.patch("qfn.tray.HotkeyManager.start", return_value=True):
                from qfn.app import QuickNotesApp

                app = QuickNotesApp()
                app.withdraw()
                app.update_idletasks()

                # Create multiple notes (tests overflow +N pill on Compact)
                app.set_size("compact", animate=False)
                for _ in range(4):
                    app.create_new_note()
                self.assertEqual(len(app.store.note_pages), 5)

                app._editor.insert("1.0", "# Hello\n- [ ] Test item\nhttps://github.com")
                app._on_notes_changed()
                app.open_search()
                app._search_bar.entry.insert(0, "Hello")
                app._on_search_query("Hello", 0)
                app.close_search()

                # Switch to tasks and complete a task to trigger progress + celebration glow
                app._select_tab("tasks")
                app._task_entry.insert(0, "! Priority task")
                app._on_task_add()
                task_id = app.store.tasks[0]["id"]
                app.store.set_task_done(task_id, True)
                app._refresh_task_status()
                app._set_task_filter("active")

                for theme in ("tokyo", "catppuccin", "paper", "violet"):
                    app.set_theme(theme)

                app.toggle_theme_studio()
                self.assertTrue(app._theme_studio.is_open)
                # Pump a few animation ticks
                for _ in range(5):
                    app.update()
                    time.sleep(0.02)
                app._theme_studio.hide()
                for _ in range(10):
                    app.update()
                    time.sleep(0.02)

                app.toggle_palette()
                self.assertTrue(app._palette.is_open)
                app._palette.hide()

                app.collapse_window()
                app.expand_window()
                app.step_font_size(1)
                app.toggle_mono_mode()
                app.toggle_markdown_hl()
                app.update()
                app.quit_app()

                self.assertTrue(temp_store_path.exists())


if __name__ == "__main__":
    unittest.main()
