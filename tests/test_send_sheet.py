"""传到 iPod: every way of sending opens the one sheet, and what is chosen there is what happens."""

import gc
import shutil
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from test_classicdrop import FIXTURES, mock_device

import app
from send_sheet import SendSheet


class SheetWindow(unittest.TestCase):
    """A main window with a test iPod loaded, and helpers to wait, find the sheet and fill the music library."""

    MODEL = None  # the catalog number the test iPod reports (MC293, a classic, has video and photos)

    def setUp(self):
        # Tk objects left by earlier tests are collected here, on the interface thread: a collection that
        # happened to run in a send's worker thread would delete them from the wrong thread and crash Tcl.
        gc.collect()
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.site = Path(self.tmp.name).resolve()
        self.device = mock_device(self.site / "IPC3", model=self.MODEL)
        self.window = app.TkinterDnD.Tk()
        self.addCleanup(self._close)
        self.ui = app.App(self.window, settings=self.site / "settings" / "settings.json")
        self.window.geometry("1100x700+28000+28000")
        self.window.update()
        for target, name, value in ((app, "BACKUPS", self.site / "backup"),
                                    (app.messagebox, "showerror", None), (app.messagebox, "showinfo", None)):
            patcher = patch.object(target, name, value) if value is not None else patch.object(target, name)
            mocked = patcher.start()
            self.addCleanup(patcher.stop)
            if name == "showerror":
                self.error = mocked
            if name == "showinfo":
                self.info = mocked
        self.ui.load(self.device.root)
        self.settle()

    def _close(self):
        for timer in self.window.tk.call("after", "info"):
            try:
                self.window.after_cancel(timer)
            except Exception:
                pass
        if self.window.winfo_exists():
            self.window.destroy()
        gc.collect()

    def settle(self, until=lambda: True, seconds=30):
        deadline = time.monotonic() + seconds
        while (self.ui.busy or not until()) and time.monotonic() < deadline:
            self.window.update()
            time.sleep(.01)
        self.assertFalse(self.ui.busy)
        self.assertTrue(until())

    def sheet(self):
        """Wait for the sheet and give it back."""
        self.settle(lambda: self.ui.sheet is not None)
        self.assertIsInstance(self.ui.sheet, SendSheet)
        return self.ui.sheet

    def tracks(self):
        return self.ui.device.library.snapshot.tracks

    def local_library(self):
        """A music folder with the three fixtures in one album, added to the library and scanned."""
        folder = self.site / "music" / "Artist" / "Album"
        folder.mkdir(parents=True)
        for name in ("tone.mp3", "aac.m4a", "lossless.m4a"):
            shutil.copy(FIXTURES / name, folder / name)
        panel = self.ui.local_panel
        panel.library.add_root(self.site / "music")
        self.ui.choose_place(("local", None))
        self.settle(lambda: panel.scanning is None and panel.library.tracks)
        panel.set_mode("albums")
        self.window.update()
        return panel


class SendSheetTests(SheetWindow):
    def test_the_bar_on_a_picked_album_opens_the_sheet_and_sends(self):
        panel = self.local_library()
        album = panel.library.albums()[0]
        panel.picked = [album.key]
        panel._selection_changed()
        self.window.update()
        bar = self.ui.selection_bar
        self.assertTrue(bar.winfo_ismapped())
        self.assertEqual(bar.title["text"], "已选 1 张专辑（3 首）")
        bar.buttons["传到 iPod"].invoke()
        sheet = self.sheet()
        self.assertEqual(sheet.plan.title, "传到「测试 iPod」")
        self.assertEqual((sheet.plan.duplicates, sheet.plan.count_text), (0, "3 首"))
        self.assertIn("auto", sheet.plan.formats)  # lossless.m4a can go in another format
        self.assertTrue(sheet.summary["text"].startswith("3 首 · 约 "))
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 3)
        self.error.assert_not_called()
        self.assertEqual(self.ui.view, "local")  # the page does not move

    def test_a_drop_and_add_files_open_the_sheet_too(self):
        event = SimpleNamespace(data=(FIXTURES / "tone.mp3").as_posix())  # tkdnd gives forward slashes
        self.ui.drop_files(event)
        self.sheet().start()
        self.settle(lambda: len(self.tracks()) == 1)
        with patch.object(app.filedialog, "askopenfilenames", return_value=(str(FIXTURES / "aac.m4a"),)):
            self.ui.pick_files()
        self.sheet().start()
        self.settle(lambda: len(self.tracks()) == 2)
        self.error.assert_not_called()

    def test_duplicates_are_skipped_replaced_or_kept_as_chosen(self):
        song = FIXTURES / "tone.mp3"
        self.ui.send_paths([song])
        self.sheet().start()
        self.settle(lambda: len(self.tracks()) == 1)
        original = self.tracks()[0].track_id

        for choice, count in (("skip", 1), ("replace", 1), ("keep_both", 2)):
            with self.subTest(choice=choice):
                self.ui.send_paths([song])
                sheet = self.sheet()
                self.assertEqual(sheet.plan.duplicates, 1)
                sheet.duplicate.set(choice)
                sheet.start()
                self.settle(lambda: self.ui.sheet is None and not self.ui.transfer_panel.running)
                self.assertEqual(len(self.tracks()), count)
                if choice == "skip":
                    self.assertEqual(self.tracks()[0].track_id, original)
        self.error.assert_not_called()

    def test_send_without_asking_skips_the_sheet_until_settings_bring_it_back(self):
        self.ui.send_paths([FIXTURES / "tone.mp3"])
        sheet = self.sheet()
        sheet.remember.set(True)
        sheet.duplicate.set("skip")
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 1)
        self.assertEqual(self.ui.send_confirm, "direct")
        self.assertIn('"send_confirm": "direct"', (self.site / "settings" / "settings.json").read_text())

        with patch.object(app, "SendSheet") as opened:
            self.ui.send_paths([FIXTURES / "aac.m4a", FIXTURES / "tone.mp3"])
            self.settle(lambda: len(self.tracks()) == 2 and not self.ui.transfer_panel.running)
            opened.assert_not_called()  # straight in; the song already there skipped, as chosen
        self.ui.set_send_confirm("ask", from_dialog=True)
        self.ui.send_paths([FIXTURES / "lossless.m4a"])
        self.sheet().cancel()
        self.assertEqual(len(self.tracks()), 2)

    def test_review_opens_the_preview_and_comes_back_to_the_sheet(self):
        with patch.object(app, "ImportDialog") as preview:
            self.ui.send_paths([FIXTURES / "tone.mp3"])
            self.sheet().review()
            self.assertIsNone(self.ui.sheet)
            kwargs = preview.call_args.kwargs
            self.assertTrue(kwargs["review"])
            (song,) = kwargs["initial"]
            from dataclasses import replace
            kwargs["on_close"](({song.key: replace(song, title="改过的歌名")}, None, True))
        sheet = self.sheet()
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 1)
        self.assertEqual(self.tracks()[0].title, "改过的歌名")

    def test_a_batch_sent_during_a_transfer_follows_it(self):
        self.ui.send_paths([FIXTURES / "tone.mp3"])
        self.sheet().start()
        self.assertTrue(self.ui.busy)
        self.ui.send_paths([FIXTURES / "aac.m4a"])
        self.assertEqual(len(self.ui.send_later), 1)
        self.sheet().start()  # the second batch's sheet opens once the first is in
        self.settle(lambda: len(self.tracks()) == 2)
        self.assertFalse(self.ui.send_later)

    def test_without_an_ipod_the_bar_says_so_and_nothing_is_sent(self):
        panel = self.local_library()
        self.ui.device = None
        self.ui.render(keep_view=True)
        panel.picked = [panel.library.albums()[0].key]
        panel._selection_changed()
        self.window.update()
        bar = self.ui.selection_bar
        self.assertEqual(bar.detail["text"], "先连接 iPod 才能传")
        self.assertEqual(str(bar.buttons["传到 iPod"]["state"]), "disabled")
        self.assertEqual(str(bar.buttons["加入歌单 ▾"]["state"]), "normal")


if __name__ == "__main__":
    unittest.main()
