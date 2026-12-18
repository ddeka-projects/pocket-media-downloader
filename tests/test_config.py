"""Settings come from a literal .env file; real environment variables override it."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from pocket_media_downloader.config import (
    FFMPEG_KEY,
    JS_RUNTIME_KEY,
    LIBRARY_KEY,
    ConfigError,
    clean_path_text,
    load_settings,
    parse_js_runtime,
    parse_library,
    save_library,
)
from pocket_media_downloader.env import read_env_file, set_env_value


class EnvFileTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / ".env"

    def test_values_are_literal(self):
        self.path.write_text(
            "\ufeff# comment\n"
            'WINDOWS="C:\\Users\\Me\\New folder"\n'
            "LITERAL='$HOME/%USERPROFILE%/#part'\n"
            "export EXTRA=a=b\nEMPTY=\n",
            encoding="utf-8",
        )
        self.assertEqual(
            read_env_file(self.path),
            {
                "WINDOWS": "C:\\Users\\Me\\New folder",
                "LITERAL": "$HOME/%USERPROFILE%/#part",
                "EXTRA": "a=b",
                "EMPTY": "",
            },
        )

    def test_invalid_files_are_rejected(self):
        for text in ("NO_EQUALS\n", "A=1\nA=2\n", 'A="open\n', "1BAD=x\n"):
            with self.subTest(text=text):
                self.path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_env_file(self.path)

    def test_set_value_replaces_or_appends_and_keeps_other_lines(self):
        self.path.write_text("# keep me\nA=1\nB=2\n", encoding="utf-8")
        set_env_value(self.path, "A", "E:\\My Archive")
        set_env_value(self.path, "C", "3")
        self.assertEqual(
            self.path.read_text(encoding="utf-8"),
            '# keep me\nA="E:\\My Archive"\nB=2\nC="3"\n',
        )
        self.assertEqual(read_env_file(self.path)["A"], "E:\\My Archive")
        with self.assertRaises(ValueError):
            set_env_value(self.path, "A", 'has "quote"')


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.env = self.root / ".env"

    def load(self, environ=None):
        return load_settings(self.env, environ=environ or {}, inputs=self.root / "inputs")

    def test_missing_library_means_first_run(self):
        self.assertIsNone(self.load())
        self.env.write_text(f"{LIBRARY_KEY}=\n", encoding="utf-8")
        self.assertIsNone(self.load())

    def test_saved_library_and_derived_paths(self):
        library = self.root / "My Archive"
        save_library(library, self.env)
        settings = self.load()
        self.assertEqual(settings.library, library)
        self.assertEqual(
            settings.database_path, library / ".pocket-media-downloader" / "library.sqlite3"
        )
        self.assertEqual(settings.staging_dir, library / ".pocket-media-downloader" / "staging")
        self.assertEqual(settings.youtube_cookies, self.root / "inputs" / "youtube" / "cookies.txt")
        self.assertEqual((settings.js_runtime, settings.js_runtime_path), ("deno", None))
        self.assertIsNone(settings.ffmpeg_location)

    def test_environment_overrides_file(self):
        save_library(self.root / "from-file", self.env)
        settings = self.load({LIBRARY_KEY: str(self.root / "from-env"), FFMPEG_KEY: "/x/ffmpeg"})
        self.assertEqual(settings.library, self.root / "from-env")
        self.assertEqual(settings.ffmpeg_location, "/x/ffmpeg")

    def test_relative_library_is_rejected(self):
        with self.assertRaises(ConfigError):
            self.load({LIBRARY_KEY: "Archive"})
        with self.assertRaises(ConfigError):
            parse_library("   ")

    def test_pasted_paths_lose_their_quotes(self):
        self.assertEqual(clean_path_text('  "/tmp/My Archive"  '), "/tmp/My Archive")
        self.assertEqual(clean_path_text("'/tmp/x'"), "/tmp/x")

    def test_js_runtime_setting(self):
        self.assertEqual(parse_js_runtime(""), ("deno", None))
        self.assertEqual(parse_js_runtime("Node"), ("node", None))
        self.assertEqual(
            parse_js_runtime('node:"C:\\Program Files\\nodejs\\node.exe"'),
            ("node", "C:\\Program Files\\nodejs\\node.exe"),
        )
        with self.assertRaises(ConfigError):
            parse_js_runtime("C:\\node.exe")
        with self.assertRaises(ConfigError):
            self.load({LIBRARY_KEY: str(self.root), JS_RUNTIME_KEY: "python"})


if __name__ == "__main__":
    unittest.main()
