"""The program's identity is set in branding.py; the build files that cannot import it must agree with it."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import branding
import i18n
import system
import updates
from version import __version__


def read(*parts):
    return PROJECT.joinpath(*parts).read_text(encoding="utf8")


class BrandingTests(unittest.TestCase):
    def test_links_point_at_this_fork(self):
        self.assertEqual(updates.REPOSITORY, branding.REPOSITORY)
        self.assertEqual(updates.PROJECT_URL, f"https://github.com/{branding.REPOSITORY}")
        self.assertTrue(updates.issue_url().startswith(branding.ISSUES_URL + "/new?"))
        self.assertNotIn("pretenderlu", branding.REPOSITORY)

    def test_version_starts_over_at_0_1(self):
        self.assertEqual(__version__, "0.1.0")

    def test_data_and_logs_are_kept_apart_from_classicdrop(self):
        self.assertEqual(system.DATA.name, branding.DATA_DIR)
        self.assertNotIn("ClassicDrop", str(system.DATA))
        self.assertNotIn("ClassicDrop", str(system.LOGS))

    def test_interface_text_names_this_program_in_both_languages(self):
        before = i18n.current()
        self.addCleanup(i18n.use, before)
        for language in ("zh", "en"):
            i18n.use(language)
            self.assertIn(branding.APP_NAME, i18n.tr("ClassicDrop · iPod 音乐管理"))
            self.assertNotIn("ClassicDrop", i18n.tr("ClassicDrop · iPod 音乐管理"))
            text = i18n.tr("该曲库使用不支持的签名方案（方案 {value}），ClassicDrop 暂不支持写入此类曲库。\n\n当前仍可浏览曲库和导出音频。",
                           value=9)  # a message written in library.py, which is kept as it is
            self.assertNotIn("ClassicDrop", text)

    def test_windows_installer_agrees(self):
        script = read("installer", f"{branding.APP_NAME}.iss")
        self.assertIn(f'#define MyAppName "{branding.APP_NAME}"', script)
        self.assertIn(f'#define MyAppPublisher "{branding.AUTHOR}"', script)
        self.assertIn(f'#define MyAppURL "{branding.PROJECT_URL}"', script)
        self.assertIn(f"AppId={{{{{branding.WINDOWS_APP_ID}}}", script)
        self.assertNotIn("CA5BFAD3-452D-4355-A542-394534B8F732", script)  # ClassicDrop's own AppId
        self.assertIn(f"OutputBaseFilename={branding.INSTALLER_PREFIX}-v{{#MyAppVersion}}", script)
        self.assertNotIn("ClassicDrop.exe", script)

    def test_builds_and_release_workflow_agree(self):
        mac = read("build_mac.sh")
        self.assertIn("branding.APP_NAME", mac)
        self.assertIn("branding.MAC_BUNDLE_ID", mac)
        self.assertIn("branding.MAC_DMG_PREFIX", mac)
        self.assertNotIn("pretenderlu", mac)
        self.assertIn("branding.APP_NAME", read("build.ps1"))
        workflow = read(".github", "workflows", "release.yml")
        self.assertNotIn("ClassicDrop", workflow)
        for name in (f"{branding.WINDOWS_ZIP_PREFIX}-x64", f"{branding.INSTALLER_PREFIX}-*.exe",
                     f"{branding.MAC_DMG_PREFIX}-${{{{ matrix.arch }}}}", f"dist/{branding.APP_NAME}.app",
                     f"installer\\{branding.APP_NAME}.iss"):
            self.assertIn(name, workflow)
        self.assertIn(f'"dist/{branding.APP_NAME}.app/Contents/MacOS/{branding.APP_NAME}"',
                      read("tools", "selftest_check.py"))
        self.assertEqual(branding.MAC_BUNDLE_ID, f"io.github.inoxixi7.{branding.APP_SLUG}")
        self.assertTrue(re.fullmatch(r"[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}", branding.WINDOWS_APP_ID))

    def test_the_cnb_mirror_is_gone(self):
        for path in ("tools/sync_cnb_release.py", ".github/workflows/sync-cnb.yml", "tests/test_sync_cnb_release.py"):
            self.assertFalse((PROJECT / path).exists(), path)
        self.assertNotIn("cnb", read("updates.py").lower())

    def test_pretenderlu_is_named_only_in_the_credits(self):
        tracked = subprocess.run(["git", "ls-files"], cwd=PROJECT, capture_output=True, text=True, check=True).stdout
        allowed = {"README.md", "README.en.md", "LICENSE", "branding.py", "docs/HANDOFF.md", "docs/S0-baseline.md",
                   "tests/test_branding.py"}
        found = []
        for name in tracked.splitlines():
            if name in allowed or name.startswith("vendor/") or not name.endswith((".py", ".md", ".yml", ".sh",
                                                                                   ".ps1", ".iss", ".txt")):
                continue
            if "pretenderlu" in (PROJECT / name).read_text(encoding="utf8", errors="ignore"):
                found.append(name)
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
