"""The iPod's audiobooks, podcasts, videos and photos pages: an empty one is a drop zone that adds its kind."""

import unittest
from unittest.mock import patch

from test_classicdrop import confirm_sheets
from test_formats_playlists import write_wave
from test_send_sheet import SheetWindow
import app


class EmptyPages(SheetWindow):
    MODEL = "MC293"

    def page(self, view):
        self.ui.choose_place(("ipod", view))
        self.window.update()
        page = self.ui.drop_page
        return page.winfo_ismapped(), page.title["text"], [b["text"] for b in page.buttons.winfo_children()]

    def test_each_empty_page_is_a_drop_zone_for_its_kind(self):
        self.assertEqual(self.page("audiobooks"), (1, "这台 iPod 上还没有有声书", ["选择文件…"]))
        self.assertEqual(self.ui.counter["text"], "0 条")
        self.assertEqual(self.page("podcasts"), (1, "这台 iPod 上还没有播客", ["选择文件…", "订阅播客（RSS）…"]))
        self.assertEqual(self.page("videos"), (1, "这台 iPod 上还没有视频", ["选择文件…"]))
        self.assertEqual(self.page("photos"), (1, "这台 iPod 上还没有照片", ["选择文件…"]))
        self.ui.choose_place(("ipod", "library"))
        self.window.update()
        self.assertFalse(self.ui.drop_page.winfo_ismapped())

    def test_the_buttons_and_a_drop_add_to_the_page_they_are_on(self):
        chosen = [str(self.site / "a.m4b")]
        with patch.object(app.filedialog, "askopenfilenames", return_value=chosen) as ask, \
                patch.object(self.ui, "send_paths") as send, patch.object(self.ui, "open_podcast_rss") as rss, \
                patch.object(self.ui, "import_photo_paths") as photos:
            for view, label in (("audiobooks", "选择有声书文件"), ("podcasts", "选择播客单集文件"),
                                ("videos", "选择视频文件")):
                self.page(view)
                self.ui.drop_page.buttons.winfo_children()[0].invoke()
                self.assertEqual(ask.call_args.kwargs["title"], label)
                send.assert_called_once_with(chosen)
                self.assertEqual(self.ui._send_kind(), {"audiobooks": "audiobook", "podcasts": "podcast"}.get(view, "music"))
                send.reset_mock()
            self.page("podcasts")
            self.ui.drop_page.buttons.winfo_children()[1].invoke()
            rss.assert_called_once()
            self.page("photos")
            self.ui.drop_page.buttons.winfo_children()[0].invoke()
            photos.assert_called_once_with(chosen, None)
            # Files dropped on the page go the same way.
            self.page("audiobooks")
            event = type("Drop", (), {"data": self.window.tk.call("list", *chosen)})()
            self.assertEqual(self.ui.drop_files(event), "copy")
            self.window.update()
            send.assert_called_once_with(chosen)

    def test_an_audiobook_chosen_on_its_empty_page_goes_in_through_the_sheet(self):
        book = self.site / "book.wav"
        write_wave(book)
        self.page("audiobooks")
        with confirm_sheets(app) as sheets, \
                patch.object(app.filedialog, "askopenfilenames", return_value=[str(book)]):
            self.ui.drop_page.buttons.winfo_children()[0].invoke()
            self.settle(lambda: bool(self.ui.device.library.snapshot.tracks))
            self.ui._transfer_done()
            self.window.update()
        self.assertEqual(len(sheets.plans), 1)
        self.assertEqual((self.ui.view, self.ui.drop_page.winfo_ismapped(), len(self.ui.rows)), ("audiobooks", 0, 1))
        self.assertEqual(self.ui.counter["text"], "1 条")

    def test_a_read_only_ipod_says_so_and_takes_nothing(self):
        self.ui.device = app.replace(self.ui.device, readonly_reason="unsigned")
        self.page("videos")
        self.assertEqual(self.ui.drop_page.body["text"], "这台 iPod 现在只读，不能添加。")
        self.assertEqual(str(self.ui.drop_page.buttons.winfo_children()[0]["state"]), "disabled")


if __name__ == "__main__":
    unittest.main()
