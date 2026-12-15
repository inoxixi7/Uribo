import hashlib
import io
import json
import re
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError, URLError

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))
import branding
import system
import updates
from updates import UpdateError, UpdateInfo, check_for_updates, download_update, notes_in_language, plain_notes, release_history, version_key
from version import __version__
DIGEST = "a" * 64
SETUP = f"{branding.INSTALLER_PREFIX}-v9.9.9.exe"


def release(tag, digest=DIGEST, size=10, name=SETUP, **extra):
    asset = {"name": name, "browser_download_url": "https://example.invalid/setup.exe", "size": size,
             "url": "https://api.example.invalid/asset/1"}
    if digest is not None:
        asset["digest"] = "sha256:" + digest
    return {"tag_name": tag, "html_url": branding.RELEASES_URL + "/" + tag,
            "assets": [{"name": f"{branding.WINDOWS_ZIP_PREFIX}-x64.zip"}, asset], "prerelease": False, "draft": False,
            "body": "- 修复若干问题", **extra}


class Reply(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def latest(payload):
    return patch.object(updates, "urlopen", return_value=Reply(json.dumps(payload).encode("utf8")))


class CheckTests(unittest.TestCase):
    def test_version_key(self):
        self.assertGreater(version_key("v1.6.10"), version_key("1.6.9"))
        self.assertEqual(version_key("1.7"), (1, 7, 0, 0, 1, 0))
        self.assertEqual(version_key("v2.0.1-beta.3"), (2, 0, 1, 0, 0, 3))
        self.assertEqual(version_key("nonsense"), (0, 0, 0, 0, 1, 0))
        # A beta sorts below its release and above the one before, so beta testers are offered the release.
        ordered = ["2.0.1", "v2.1.0-beta.1", "2.1.0-beta.2", "v2.1.0-beta.10", "2.1.0", "2.1.1"]
        self.assertEqual(sorted(ordered, key=version_key), ordered)
        self.assertEqual(version_key("v2.1.0"), version_key("2.1.0"))

    def test_newer_release_with_digest_offers_the_installer(self):
        with latest(release("v9.9.9")) as opened:
            info = check_for_updates("1.5.1")
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, f"https://api.github.com/repos/{branding.REPOSITORY}/releases/latest")
        self.assertEqual(request.get_header("User-agent"), f"{branding.APP_NAME}/{__version__}")
        import ssl
        self.assertIsInstance(opened.call_args.kwargs.get("context"), ssl.SSLContext)
        if system.MAC:
            # macOS is never offered the Windows installer; the release page opens instead.
            self.assertEqual((info.version, info.download_url, info.installer_name, info.size, info.sha256,
                              info.alternate_url, info.notes),
                             ("v9.9.9", "", "", 0, "", "", "- 修复若干问题"))
        else:
            self.assertEqual((info.version, info.download_url, info.installer_name, info.size, info.sha256, info.notes),
                             ("v9.9.9", "https://example.invalid/setup.exe", SETUP, 10, DIGEST,
                              "- 修复若干问题"))
            self.assertEqual(info.alternate_url, "https://api.example.invalid/asset/1")

    def test_release_that_cannot_be_verified_only_offers_its_page(self):
        for payload in (release("v9.9.9", digest=None), release("v9.9.9", digest="12"),
                        release("v9.9.9", name=f"{branding.APP_NAME}-1.5.1.exe"),
                        release("v9.9.9", name="ClassicDropSetup-v9.9.9.exe")):
            with self.subTest(payload=payload["assets"][1]), latest(payload):
                info = check_for_updates("1.5.1")
            self.assertEqual((info.download_url, info.sha256, info.installer_name), ("", "", ""))
            self.assertTrue(info.url.startswith("https://github.com/"))

    def test_mac_picks_the_dmg_for_the_machine_arch(self):
        dmg = {"name": f"{branding.MAC_DMG_PREFIX}-arm64-v9.9.9.dmg", "browser_download_url": "https://example.invalid/m.dmg",
               "size": 20, "url": "https://api.example.invalid/asset/2", "digest": "sha256:" + DIGEST}
        payload = release("v9.9.9")
        payload["assets"].append(dmg)
        with patch.object(system, "MAC", True), patch.object(updates, "mac_arch", return_value="arm64"),                 latest(payload):
            info = check_for_updates("1.5.1")
        self.assertEqual((info.download_url, info.installer_name, info.size, info.sha256),
                         ("https://example.invalid/m.dmg", dmg["name"], 20, DIGEST))
        # Under Rosetta the hardware is still Apple Silicon.
        with patch.object(system, "MAC", True), patch.object(updates, "mac_arch", return_value="x64"),                 latest(payload):
            info = check_for_updates("1.5.1")
        self.assertEqual((info.download_url, info.installer_name), ("", ""))
        # Missing or bad digest: only the page is offered, same as the Windows installer.
        dmg["digest"] = "sha256:12"
        with patch.object(system, "MAC", True), patch.object(updates, "mac_arch", return_value="arm64"),                 latest(payload):
            info = check_for_updates("1.5.1")
        self.assertEqual((info.download_url, info.installer_name), ("", ""))

    def test_same_older_draft_and_prerelease_are_ignored(self):
        for payload in (release("v1.5.1"), release("v1.5.0"), release("v9.9.9", prerelease=True),
                        release("v9.9.9", draft=True)):
            with self.subTest(payload=payload), latest(payload) as opened:
                self.assertIsNone(check_for_updates("1.5.1"))
                opened.assert_called_once()

    def test_unreadable_github_metadata_is_an_error_and_nothing_else_is_asked(self):
        bad_assets = release("v9.9.9")
        bad_assets["assets"] = {"unexpected": "object"}
        for corrupt in (b"<html>proxy sign-in</html>", b"\xff", b'{"message":"gateway"}',
                        *[json.dumps(payload).encode() for payload in (["unexpected"], release(""), bad_assets,
                          release("v9.9.9", html_url="https://example.invalid/phish"))]):
            with self.subTest(corrupt=corrupt), patch.object(updates, "urlopen", side_effect=[Reply(corrupt)]) as opened, \
                    self.assertRaises((UpdateError, ValueError)):
                check_for_updates("1.5.1")
            self.assertEqual(opened.call_count, 1)

    def test_missing_notes_are_empty(self):
        payload = release("v9.9.9")
        del payload["body"]
        with latest(payload):
            self.assertEqual(check_for_updates("1.5.1").notes, "")

    def test_github_unreachable_is_reported_without_a_mirror(self):
        with patch.object(updates, "urlopen", side_effect=[URLError("gh-offline")]) as opened:
            with self.assertRaisesRegex(URLError, "gh-offline"):
                check_for_updates("1.5.1")
        self.assertEqual(opened.call_count, 1)


class HistoryTests(unittest.TestCase):
    def test_published_releases_newest_first_with_readable_notes(self):
        older = release("v1.5.1", published_at="2026-11-22T12:27:38Z",
                        body="## 下载\r\n\r\n- **`a.exe`**：见 [Issues](https://x.invalid/i)。\r\n")
        newest = release("v9.9.9", published_at="2026-12-01T08:00:00Z")
        payload = [older, release("v9.9.10", draft=True), newest, release("v10.0.0", prerelease=True),
                   release("v0.9", html_url="https://example.invalid/phish"), "unexpected", release("", body="no tag")]
        with latest(payload) as opened:
            releases, update = release_history("1.5.1")
        self.assertEqual(opened.call_args.args[0].full_url,
                         f"https://api.github.com/repos/{branding.REPOSITORY}/releases?per_page=30")
        self.assertEqual([(r.version, r.published, r.notes) for r in releases],
                         [("v9.9.9", "2026-12-01", "· 修复若干问题"), ("v1.5.1", "2026-11-22", "下载\n\n· a.exe：见 Issues。")])
        self.assertTrue(all(r.url.startswith("https://github.com/") for r in releases))
        self.assertEqual((update.version, update.installer_name, update.sha256),
                         ("v9.9.9", "", "") if system.MAC else ("v9.9.9", SETUP, DIGEST))
        with latest(payload):
            self.assertIsNone(release_history("9.9.9")[1])
        with latest([]):
            self.assertEqual(release_history("1.5.1"), ((), None))
        with patch.object(updates, "urlopen", side_effect=[
            Reply(b'{"message":"API rate limit exceeded"}')
        ]), self.assertRaisesRegex(UpdateError, "无法识别"):
            release_history("1.5.1")

    def test_plain_notes(self):
        self.assertEqual(plain_notes("# 标题\n\n* 一\n  - 二\n__粗__ 与 `码`\n"), "标题\n\n· 一\n  · 二\n粗 与 码")
        self.assertEqual(plain_notes("  \n"), "")

    def test_bilingual_notes_show_the_interface_language(self):
        notes = "### 新功能\n- 英文界面\n\n---\n<!-- en -->\n### New\n- English interface\n"
        self.assertEqual(notes_in_language(notes, english=False), "### 新功能\n- 英文界面")
        self.assertEqual(notes_in_language(notes, english=True).strip(), "### New\n- English interface")
        self.assertEqual(plain_notes(notes), "新功能\n· 英文界面")  # the tests run in Chinese
        self.assertEqual(notes_in_language("只有中文\n", english=True), "只有中文\n")

    def test_history_from_github_only(self):
        with patch.object(updates, "urlopen", side_effect=[URLError("blocked")]) as opened:
            with self.assertRaisesRegex(URLError, "blocked"):
                release_history("1.5.1")
        self.assertEqual(opened.call_count, 1)


class DownloadTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.target = Path(temp.name).resolve() / "updates" / "setup.exe"
        self.content = b"installer-bytes" * 1000
        self.info = UpdateInfo("v9.9.9", "https://github.com/x", "https://dl.invalid/setup.exe", "setup.exe",
                               len(self.content), hashlib.sha256(self.content).hexdigest(), "https://api.invalid/asset")

    def run_download(self, replies, info=None):
        steps = []
        with patch.object(updates, "urlopen", side_effect=replies) as opened, patch.object(updates.time, "sleep"):
            try:
                return download_update(info or self.info, self.target, lambda done, total: steps.append((done, total))), opened, steps
            except UpdateError as error:
                return error, opened, steps

    def leftovers(self):
        return sorted(p.name for p in self.target.parent.iterdir()) if self.target.parent.exists() else []

    def test_verified_download_reports_progress(self):
        result, opened, steps = self.run_download([Reply(self.content)])
        self.assertEqual((result, result.read_bytes(), steps[-1]), (self.target, self.content, (len(self.content),) * 2))
        self.assertEqual(self.leftovers(), ["setup.exe"])
        self.assertEqual(opened.call_args.args[0].get_header("Accept"), "application/octet-stream")

    def test_wrong_checksum_is_refused_without_retrying(self):
        result, opened, _ = self.run_download([Reply(self.content)] * 4, UpdateInfo(
            "v9.9.9", "https://github.com/x", "https://dl.invalid/setup.exe", "setup.exe", len(self.content), "0" * 64))
        self.assertIn("校验失败", str(result))
        self.assertEqual((opened.call_count, self.leftovers()), (1, []))

    def test_dropped_connections_are_retried_then_the_asset_api_is_used(self):
        result, opened, _ = self.run_download([Reply(self.content[:100]), URLError("reset"), Reply(self.content)])
        self.assertEqual(result.read_bytes(), self.content)
        self.assertEqual([call.args[0].full_url for call in opened.call_args_list],
                         ["https://dl.invalid/setup.exe", "https://dl.invalid/setup.exe", "https://api.invalid/asset"])

    def test_short_download_gives_up_after_every_address(self):
        result, opened, _ = self.run_download([Reply(self.content[:100]) for _ in range(4)])
        self.assertIn("不完整", str(result))
        self.assertEqual((opened.call_count, self.leftovers()), (4, []))

    def test_server_errors_retry_and_client_errors_stop(self):
        def failure(code):
            return HTTPError("https://dl.invalid", code, "error", {}, None)
        result, opened, _ = self.run_download([failure(503), failure(429), Reply(self.content)])
        self.assertEqual((result, opened.call_count), (self.target, 3))
        self.target.unlink()
        result, opened, _ = self.run_download([failure(404), Reply(self.content)])
        self.assertIn("下载失败", str(result))
        self.assertEqual((opened.call_count, self.leftovers()), (1, []))

    def test_a_stalled_download_moves_on_and_continues_from_what_arrived(self):
        class Trickle(Reply):
            """Half the file at full speed, then 1 KB per minute: never hits the socket timeout."""
            def __init__(self, data, clock):
                super().__init__(data)
                self.clock = clock

            def read1(self, size=-1):
                if self.tell() >= 5000:
                    self.clock[0] += 61
                    return super().read1(1024)
                return super().read1(5000 - self.tell())

        class Rest(Reply):
            status = 206

            def __init__(self, data, offset):
                super().__init__(data[offset:])
                self.headers = {"Content-Range": f"bytes {offset}-{len(data) - 1}/{len(data)}"}

        clock = [0.0]
        with patch.object(updates.time, "monotonic", side_effect=lambda: clock[0]):
            result, opened, steps = self.run_download([Trickle(self.content, clock), Rest(self.content, 6024)])
        self.assertEqual(result.read_bytes(), self.content)
        self.assertEqual(opened.call_count, 2)
        self.assertEqual(opened.call_args_list[1].args[0].get_header("Range"), "bytes=6024-")
        self.assertEqual(steps[-1], (len(self.content),) * 2)
        self.assertEqual(self.leftovers(), ["setup.exe"])

    def test_a_server_that_ignores_range_restarts_and_a_bad_join_is_fetched_again(self):
        # 200 instead of 206: the whole file comes again and replaces the partial one.
        result, opened, _ = self.run_download([Reply(self.content[:4000]), Reply(self.content)])
        self.assertEqual(result.read_bytes(), self.content)
        self.target.unlink()

        class WrongRest(Reply):
            status = 206

            def __init__(self, offset):
                super().__init__(b"x" * (len(self.content_ref) - offset))
                self.headers = {"Content-Range": f"bytes {offset}-{len(self.content_ref) - 1}/{len(self.content_ref)}"}
        WrongRest.content_ref = self.content
        # A joined file that fails the checksum is thrown away and downloaded again in full, not installed.
        result, opened, _ = self.run_download([Reply(self.content[:4000]), WrongRest(4000), Reply(self.content)])
        self.assertEqual(result.read_bytes(), self.content)
        self.assertEqual(opened.call_args_list[2].args[0].get_header("Range"), None)

    def test_download_needs_an_installer_and_a_checksum(self):
        for info, text in ((UpdateInfo("v9.9.9", "https://github.com/x"), "没有可自动安装"),
                           (UpdateInfo("v9.9.9", "https://github.com/x", "https://dl.invalid/setup.exe"), "缺少安装包校验")):
            result, opened, _ = self.run_download([], info)
            self.assertIn(text, str(result))
            opened.assert_not_called()

    def test_forbidden_download_switches_addresses_but_bad_hash_stops(self):
        info = self.info
        forbidden = HTTPError(info.download_url, 403, "Forbidden", {}, None)
        result, opened, _ = self.run_download([forbidden, Reply(self.content)], info)
        self.assertEqual(result.read_bytes(), self.content)
        # A refused address is not asked again; GitHub's asset API is the other way in.
        self.assertEqual([c.args[0].full_url for c in opened.call_args_list], [info.download_url, info.alternate_url])
        self.target.unlink()

        result, opened, _ = self.run_download([forbidden, Reply(b"x" * len(self.content))], info)
        self.assertIn("校验失败", str(result))
        self.assertEqual((opened.call_count, self.leftovers()), (2, []))

        denied_everywhere = [forbidden, HTTPError(info.alternate_url, 403, "Forbidden", {}, None)]
        result, opened, _ = self.run_download(denied_everywhere, info)
        self.assertIsInstance(result, UpdateError)
        self.assertEqual((opened.call_count, self.leftovers()), (2, []))


class ReleaseConsistencyTests(unittest.TestCase):
    def test_version_is_stated_once_and_matches_the_documents(self):
        # A release is three numbers; a pre-release adds -alpha.N, -beta.N or -rc.N.
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?$")
        for name in ("README.md", "README.en.md"):
            readme = (PROJECT / name).read_text(encoding="utf8")
            self.assertTrue(readme.startswith(f"# {branding.APP_NAME} {__version__}\n"), name)
            self.assertEqual(set(re.findall(re.escape(branding.INSTALLER_PREFIX) + r"-v([\d.]+(?:-[a-z]+\.\d+)?)\.exe", readme)),
                             {__version__}, name)
        for name in ("app.py", "import_dialog.py", "updates.py"):
            self.assertNotIn(__version__, (PROJECT / name).read_text(encoding="utf8"), name)

    def test_installer_and_workflow_use_the_same_names(self):
        script = (PROJECT / "installer" / f"{branding.APP_NAME}.iss").read_text(encoding="utf8")
        self.assertIn(f"OutputBaseFilename={branding.INSTALLER_PREFIX}-v{{#MyAppVersion}}", script)
        self.assertTrue(updates.INSTALLER.fullmatch(f"{branding.INSTALLER_PREFIX}-v{__version__}.exe"))
        self.assertIn(updates.REPOSITORY, script)
        workflow = (PROJECT / ".github" / "workflows" / "release.yml").read_text(encoding="utf8")
        self.assertIn(f"{branding.INSTALLER_PREFIX}-*.exe", workflow)
        self.assertIn("--draft", workflow)
