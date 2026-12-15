"""Files dragged into the window: 放到资料库, 直接传到 iPod, and the sidebar's iPod card.

Each zone is tried with a folder, a single file, a CUE image and an .m3u8 playlist. The drags themselves are
tkdnd's; here the zones' handlers are called as tkdnd would call them.
"""

import shutil
from types import SimpleNamespace
from unittest.mock import patch

from test_classicdrop import FIXTURES
from test_cue import write_album_wav
from test_send_sheet import SheetWindow

import local_library
from drop_zone import IPOD, LIBRARY


CUE = ('TITLE "现场版"\nPERFORMER "原歌手"\nFILE "live.wav" WAVE\n'
       '  TRACK 01 AUDIO\n    TITLE "序曲"\n    INDEX 01 00:00:00\n'
       '  TRACK 02 AUDIO\n    TITLE "主打"\n    INDEX 01 00:02:00\n'
       '  TRACK 03 AUDIO\n    TITLE "安可"\n    INDEX 01 00:04:00\n')


class DropZones(SheetWindow):
    def setUp(self):
        super().setUp()
        self.folder = self.site / "drops" / "Artist" / "Album"
        self.folder.mkdir(parents=True)
        for name in ("tone.mp3", "aac.m4a", "lossless.m4a"):
            shutil.copy(FIXTURES / name, self.folder / name)
        self.single = self.site / "loose" / "aac.m4a"
        self.single.parent.mkdir()
        shutil.copy(FIXTURES / "aac.m4a", self.single)
        cue_folder = self.site / "cue"
        cue_folder.mkdir()
        write_album_wav(cue_folder / "live.wav", seconds=6)
        self.cue = cue_folder / "live.cue"
        self.cue.write_text(CUE, encoding="utf-8")
        self.m3u8 = self.site / "lists" / "通勤.m3u8"
        self.m3u8.parent.mkdir()
        order = [self.folder / "lossless.m4a", self.folder / "tone.mp3"]
        self.m3u8.write_text("#EXTM3U\n" + "".join(f"{p}\n" for p in order), encoding="utf-8")
        self.order = [str(p) for p in order]
        self.statuses = []
        patcher = patch.object(self.ui.local_panel, "on_status", side_effect=self.statuses.append)
        patcher.start()
        self.addCleanup(patcher.stop)

    def drop(self, zone, *paths):
        """Drop paths on a zone as tkdnd does: the zones show, the pointer is over zone, then the drop."""
        overlay = self.ui.drop_overlay
        self.assertEqual(self.ui._drag_in(), "refuse_drop")  # the page itself does not take it
        self.assertTrue(overlay.shown)
        self.assertEqual(overlay._enter(zone), "copy")
        event = SimpleNamespace(data=self.window.tk.call("list", *map(str, paths)))
        self.assertEqual(overlay._drop(zone, event), "copy")
        self.assertFalse(overlay.shown)
        self.assertIsNone(self.ui.sidebar.drop_state)
        self.window.update()

    def library(self):
        return self.ui.local_panel.library

    def scanned(self):
        self.settle(lambda: self.ui.local_panel.scanning is None)
        self.window.update()

    # --- 放到资料库 -----------------------------------------------------------------------------------------

    def test_a_folder_dropped_on_the_library_becomes_a_music_folder(self):
        self.drop(LIBRARY, self.site / "drops")
        self.scanned()
        self.assertEqual(self.library().roots, [str(self.site / "drops")])
        self.assertEqual(len(self.library().tracks), 3)
        self.assertEqual(self.ui.view, "local")
        self.assertIn("已加入资料库：1 个文件夹，正在读取。", self.statuses)
        self.assertEqual(len(self.tracks()), 0)  # the iPod is not touched
        # The same folder again changes nothing.
        self.drop(LIBRARY, self.site / "drops")
        self.assertEqual(self.statuses[-1], "这些已经在资料库里了。")

    def test_a_single_file_joins_music_and_stays_through_scans(self):
        self.drop(LIBRARY, self.single)
        self.scanned()
        self.assertEqual(self.library().files, [str(self.single)])
        self.assertEqual(list(self.library().tracks), [str(self.single)])
        # Adding and removing a folder later keeps it.
        self.drop(LIBRARY, self.site / "drops")
        self.scanned()
        self.assertEqual(len(self.library().tracks), 4)
        self.library().remove_root(str(self.site / "drops"))
        self.assertEqual(list(self.library().tracks), [str(self.single)])
        self.ui.local_panel.rescan()
        self.scanned()
        self.assertEqual(list(self.library().tracks), [str(self.single)])
        # It is kept in the saved library too.
        saved = local_library.LocalLibrary.load(self.ui.local_panel.store)
        self.assertEqual(saved.files, [str(self.single)])

    def test_a_cue_image_is_left_for_the_ipod_zone(self):
        self.drop(LIBRARY, self.cue, self.site / "notes.txt")
        self.scanned()
        self.assertEqual((self.library().roots, self.library().files, self.library().tracks), ([], [], {}))
        self.assertEqual(self.statuses[-1], "CUE 整轨要拖到「直接传到 iPod」，在那里分轨；1 个文件不是音乐，已跳过。")

    def test_an_m3u8_becomes_a_playlist_in_the_library(self):
        self.drop(LIBRARY, self.site / "drops")
        self.scanned()
        self.drop(LIBRARY, self.m3u8)
        playlists = self.library().playlists
        self.assertEqual([(p.name, p.paths) for p in playlists], [("通勤", self.order)])
        self.assertEqual((self.ui.view, self.ui.local_panel.playlist_uid), ("local", playlists[0].uid))
        self.assertEqual(len(self.tracks()), 0)

    # --- 直接传到 iPod -------------------------------------------------------------------------------------

    def test_a_folder_dropped_on_the_ipod_opens_the_sheet_and_goes_in(self):
        self.drop(IPOD, self.site / "drops")
        sheet = self.sheet()
        self.assertEqual((sheet.plan.title, sheet.plan.count_text), ("传到「测试 iPod」", "3 首"))
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 3)
        self.error.assert_not_called()
        self.assertEqual(self.library().roots, [])  # the library is not touched

    def test_a_single_file_dropped_on_the_ipod(self):
        self.drop(IPOD, self.single)
        sheet = self.sheet()
        self.assertEqual(sheet.plan.count_text, "1 首")
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 1)
        self.assertEqual(self.tracks()[0].metadata.file_format, "AAC audio file")

    def test_a_cue_image_dropped_on_the_ipod_is_split_into_its_tracks(self):
        self.drop(IPOD, self.cue)
        sheet = self.sheet()
        self.assertEqual(sheet.plan.count_text, "3 首")
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 3)
        self.assertEqual(sorted(t.title for t in self.tracks()), sorted(["序曲", "主打", "安可"]))

    def test_an_m3u8_dropped_on_the_ipod_becomes_an_ipod_playlist_in_its_order(self):
        self.drop(IPOD, self.m3u8)
        sheet = self.sheet()
        self.assertEqual((sheet.plan.title, sheet.plan.count_text), ("把歌单「通勤」传到 iPod", "2 首"))
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 2)
        self.ui._transfer_done()
        self.window.update()
        snap = self.ui.device.library.snapshot
        listed = next(p for p in snap.playlists if p.name == "通勤")
        by_id = {t.track_id: t for t in snap.tracks}
        self.assertEqual([by_id[i].metadata.file_format for i in listed.track_ids],
                         ["Apple Lossless audio file", "MPEG audio file"])

    # --- the sidebar's card, and what the zones show ------------------------------------------------------

    def test_the_ipod_card_glows_while_dragging_and_takes_a_drop(self):
        sidebar = self.ui.sidebar
        self.ui._drag_in()
        self.assertEqual(sidebar.drop_state, "ready")
        canvas = sidebar.canvas
        left, top, right, bottom = canvas.bbox("card")
        x = canvas.winfo_rootx() + (left + right) // 2
        y = canvas.winfo_rooty() + (top + bottom) // 2 - int(canvas.canvasy(0))
        over = SimpleNamespace(x_root=x, y_root=y, data=self.single.as_posix())
        self.assertEqual(sidebar._drag_over(over), "copy")
        self.assertEqual(sidebar.drop_state, "hover")
        away = SimpleNamespace(x_root=canvas.winfo_rootx() + 4, y_root=canvas.winfo_rooty() + 4, data="")
        self.assertEqual(sidebar._drag_over(away), "refuse_drop")
        self.assertEqual(sidebar.drop_state, "ready")
        self.assertEqual(sidebar._dropped(over), "copy")
        self.assertFalse(self.ui.drop_overlay.shown)
        self.window.update()
        sheet = self.sheet()
        self.assertEqual(sheet.plan.count_text, "1 首")

    def test_dragging_out_of_the_window_puts_the_page_back(self):
        overlay = self.ui.drop_overlay
        self.ui._drag_in()
        overlay._enter(IPOD)
        overlay._leave()
        overlay._enter_gap()  # crossing the gap between the zones keeps them
        self.window.after(300, lambda: None)
        self.settle(lambda: True)
        self.assertTrue(overlay.shown)
        overlay._leave()
        self.settle(lambda: not overlay.shown, seconds=3)
        self.assertIsNone(self.ui.sidebar.drop_state)

    def test_without_an_ipod_the_ipod_zone_says_so_and_refuses(self):
        self.ui.device = None
        self.ui._drag_in()
        overlay = self.ui.drop_overlay
        self.assertEqual((overlay.ipod_ready, overlay.ipod_note), (False, "先连接 iPod 才能传"))
        self.assertEqual(overlay._enter(IPOD), "refuse_drop")
        texts = [overlay.zones[IPOD].itemcget(i, "text") for i in overlay.zones[IPOD].find_withtag("hint")]
        self.assertEqual(texts, ["先连接 iPod 才能传"] if overlay.zones[IPOD].winfo_width() > 60 else [])
        self.assertEqual(overlay._enter(LIBRARY), "copy")
        overlay.hide()


if __name__ == "__main__":
    import unittest
    unittest.main()
