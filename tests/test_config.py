import tempfile
import unittest
from pathlib import Path

from driftwatch.config import ConfigError, load_config


class ConfigTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "watches.toml"
            path.write_text(text, encoding="utf-8")
            return load_config(path)

    def test_minimal_config_uses_defaults(self):
        config = self.load('[[watch]]\nurl = "https://example.com/"\n')
        self.assertEqual(len(config.watches), 1)
        self.assertEqual(config.watches[0].url, "https://example.com/")
        self.assertGreater(config.settings.timeout_seconds, 0)

    def test_settings_override(self):
        config = self.load(
            '[settings]\nmax_retries = 5\nmin_interval_per_host_seconds = 0.25\n'
            '[[watch]]\nurl = "https://example.com/"\nname = "Ex"\n'
        )
        self.assertEqual(config.settings.max_retries, 5)
        self.assertEqual(config.watches[0].name, "Ex")

    def test_rejects_non_http_url(self):
        with self.assertRaises(ConfigError):
            self.load('[[watch]]\nurl = "ftp://example.com/file"\n')

    def test_rejects_url_without_host(self):
        with self.assertRaises(ConfigError):
            self.load('[[watch]]\nurl = "https:///path"\n')

    def test_rejects_duplicate_urls(self):
        with self.assertRaises(ConfigError):
            self.load(
                '[[watch]]\nurl = "https://example.com/"\n'
                '[[watch]]\nurl = "https://example.com/"\n'
            )

    def test_rejects_unknown_keys(self):
        with self.assertRaises(ConfigError):
            self.load('[[watch]]\nurl = "https://example.com/"\nextra = 1\n')

    def test_rejects_empty_watch_list(self):
        with self.assertRaises(ConfigError):
            self.load("[settings]\nmax_retries = 1\n")

    def test_rejects_invalid_settings(self):
        with self.assertRaises(ConfigError):
            self.load(
                '[settings]\nmax_workers = 0\n'
                '[[watch]]\nurl = "https://example.com/"\n'
            )

    def test_missing_file(self):
        with self.assertRaises(ConfigError):
            load_config("definitely-missing-watches.toml")


if __name__ == "__main__":
    unittest.main()
