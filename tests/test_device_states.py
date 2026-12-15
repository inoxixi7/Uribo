"""传到 iPod in the four states that stop or slow it: no iPod, a read-only one, a model nobody has tried yet,
and a batch that does not fit. The bar and the playlist page say why first; the sheet is the last word."""

from pathlib import Path
import tkinter as tk
import unittest
from unittest.mock import patch

from test_send_sheet import SheetWindow
import app


def buttons(sheet):
    """The texts of the buttons at the foot of a sheet."""
    return [b["text"] for b in sheet.start_button.master.winfo_children()]


class States(SheetWindow):
    def pick_album(self):
        panel = self.local_library()
        panel.picked = [panel.library.albums()[0].key]
        panel._selection_changed()
        self.window.update()
        return panel

    def playlist_page(self, panel):
        paths = [Path(p) for p in panel.library.tracks]
        uid = panel.library.new_playlist("通勤", paths).uid
        panel.open_playlist(uid)
        self.window.update()
        return paths

    def send_menu_state(self, panel):
        """The state of 传到 iPod… on the right-click menu of the song table."""
        panel.set_mode("songs")
        self.window.update()
        panel.tree.selection_set(panel.tree.get_children()[0])
        with patch.object(tk.Menu, "tk_popup", autospec=True) as popup:
            panel._context(type("Click", (), {"x_root": 0, "y_root": 0, "y": 5})())
        menu = popup.call_args.args[0]
        index = next(i for i in range(menu.index("end") + 1)
                     if menu.type(i) == "command" and menu.entrycget(i, "label") == "传到 iPod…")
        return str(menu.entrycget(index, "state"))


class NoIpod(States):
    def test_without_an_ipod_sending_is_off_everywhere_and_the_rest_works(self):
        panel = self.pick_album()
        self.ui.device = None
        self.ui.render(keep_view=True)
        self.ui._show_selection()
        self.window.update()
        bar = self.ui.selection_bar
        self.assertEqual((bar.detail["text"], str(bar.buttons["传到 iPod"]["state"])), ("先连接 iPod 才能传", "disabled"))
        self.assertEqual(str(bar.buttons["加入歌单 ▾"]["state"]), "normal")  # choosing songs and lists still works
        self.assertEqual(self.send_menu_state(panel), "disabled")
        self.playlist_page(panel)
        self.assertEqual((str(panel.send_button["state"]), panel.send_note["text"], panel.send_note.winfo_manager()),
                         ("disabled", "先连接 iPod 才能传", "pack"))
        # The sidebar says how one turns up.
        texts = [self.ui.sidebar.canvas.itemcget(i, "text") for i in self.ui.sidebar.canvas.find_all()
                 if self.ui.sidebar.canvas.type(i) == "text"]
        self.assertTrue({"没有连接 iPod", "插上后会自动出现在这里", "选择 iPod 文件夹…"} <= set(texts))
        with patch.object(app.messagebox, "showinfo") as told:
            self.ui.send_paths(list(panel.library.tracks))
        self.assertEqual(told.call_args.args[1], "先连接 iPod 才能传。")
        self.assertIsNone(self.ui.sheet)


class ReadOnly(States):
    def test_a_read_only_ipod_turns_sending_off_with_its_reason_and_the_sheet_only_explains(self):
        panel = self.pick_album()
        self.ui.device = app.replace(self.ui.device, readonly_reason="unsigned")
        self.ui.render(keep_view=True)
        self.ui._show_selection()
        self.window.update()
        bar = self.ui.selection_bar
        why = "只读：曲库缺少签名，要先用 iTunes 同步一次"
        self.assertEqual((bar.detail["text"], str(bar.buttons["传到 iPod"]["state"])), (why, "disabled"))
        self.assertEqual(self.send_menu_state(panel), "disabled")
        paths = self.playlist_page(panel)
        self.assertEqual((str(panel.send_button["state"]), panel.send_note["text"]), ("disabled", why))
        # Any other way in gets the sheet with the reason and 知道了 alone.
        self.ui.send_paths(paths)
        sheet = self.ui.sheet
        self.assertEqual((sheet.plan.title, sheet.summary["text"], buttons(sheet)),
                         ("不能传到「测试 iPod」", "3 首", ["知道了"]))
        self.assertEqual(sheet.plan.readonly[0], "曲库缺少签名，要先用 iTunes 同步一次")
        self.assertIsNone(sheet.format_box)
        self.window.update()  # Windows sends no pointer event to a window not yet shown
        sheet.help_link.event_generate("<Button-1>")
        self.assertIn("iTunes", self.info.call_args.args[1])  # 了解怎么解决: the whole explanation
        sheet.start()  # Return and the button both just close it
        self.window.update()
        self.assertEqual((self.ui.sheet, len(self.tracks())), (None, 0))
        self.assertFalse(self.ui.busy)


class UntriedModel(States):
    MODEL = "MB754"  # nano 4th generation: not tried on a real one yet

    def test_the_first_write_to_an_untried_model_warns_on_the_sheet_not_in_a_dialog(self):
        self.assertFalse(self.ui.device.profile.proven)
        panel = self.pick_album()
        with patch.object(app.messagebox, "askyesno") as asked:
            self.ui.selection_bar.buttons["传到 iPod"].invoke()
            sheet = self.sheet()
            self.assertIn("nano", sheet.plan.unverified)
            self.assertEqual(buttons(sheet), ["取消", "我了解，开始传输"])
            sheet.start()  # without 这一代机型以后不再提醒
            self.settle(lambda: len(self.tracks()) == 3)
        asked.assert_not_called()
        self.error.assert_not_called()
        self.assertEqual(self.ui.confirmed_unverified, set())
        # Not ticked: the next batch warns again; ticked, never after.
        panel.picked = [panel.library.albums()[0].key]
        panel._selection_changed()
        self.ui._transfer_done()
        self.ui.selection_bar.buttons["传到 iPod"].invoke()
        sheet = self.sheet()
        self.assertTrue(sheet.plan.unverified)
        sheet.quiet.set(True)
        sheet.duplicate.set("keep_both")
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 6)
        self.assertEqual(self.ui.confirmed_unverified, {"iPod Nano|4th Gen"})
        self.ui._transfer_done()
        self.ui.selection_bar.buttons["传到 iPod"].invoke()
        sheet = self.sheet()
        self.assertEqual((sheet.plan.unverified, buttons(sheet)[-1]), ("", "开始传输"))
        sheet.cancel()


class NoRoom(States):
    MODEL = "MC293"  # a classic: lossless goes in as ALAC, or as AAC to save room

    def open(self, free):
        with patch.object(app.space, "free_space", return_value=free):
            self.ui.selection_bar.buttons["传到 iPod"].invoke()
            return self.sheet()

    def test_a_batch_that_does_not_fit_turns_the_button_off_and_says_how_much_is_missing(self):
        self.pick_album()
        sheet = self.open(1024)
        self.window.update()
        self.assertTrue(sheet.room.winfo_ismapped())
        self.assertTrue(sheet.room_title["text"].startswith("还差 "))
        self.assertTrue(sheet.room_title["text"].endswith("，一首都不会写入"))
        self.assertEqual(str(sheet.start_button["state"]), "disabled")
        self.assertNotIn("传完剩", sheet.summary["text"])
        sheet.start()  # and Return: nothing happens while it does not fit
        self.window.update()
        self.assertIs(self.ui.sheet, sheet)
        sheet.cancel()
        self.window.update()
        self.assertEqual(len(self.tracks()), 0)
        # Room for the AAC version only: the tip says so, and choosing it lets the batch go. (The short test
        # clips come out larger as AAC than as ALAC, so the sizes are set here.)
        mb = 2 ** 20
        sheet = self.open(5 * mb)
        sheet.plan.sizes, sheet.plan.dup_sizes = {"auto": 10 * mb, "cd": 8 * mb, "aac": 3 * mb}, {}
        sheet._show_summary()
        self.assertEqual(sheet.room_title["text"], "还差 5 MB，一首都不会写入")
        self.assertEqual(sheet.room_tip["text"], "可以少选一些，或把格式改成 AAC（预计省 7 MB，够了）。")
        sheet.format_box.current(sheet.plan.formats.index("cd"))
        sheet._pick_format()
        self.assertEqual(sheet.room_tip["text"], "可以少选一些，或把格式改成 AAC（预计省 5 MB，够了）。")
        sheet.plan.sizes["aac"] = 7 * mb
        sheet._show_summary()
        self.assertTrue(sheet.room_tip["text"].endswith("还不够）。"))
        sheet.plan.sizes["aac"] = 3 * mb
        sheet.format_box.current(sheet.plan.formats.index("aac"))
        sheet._pick_format()
        self.window.update()
        self.assertEqual((sheet.room.winfo_ismapped(), str(sheet.start_button["state"])), (0, "normal"))
        self.assertIn("传完剩 2 MB", sheet.summary["text"])
        sheet.start()
        self.settle(lambda: len(self.tracks()) == 3)
        self.error.assert_not_called()

    def test_songs_already_on_the_ipod_count_only_when_kept_twice(self):
        sheet = self.sheet_for_duplicates()
        need = sheet._size("auto")
        self.assertEqual(need, 0)  # all three are there: skipping them writes nothing
        sheet.duplicate.set("keep_both")
        sheet._show_summary()
        self.window.update()
        self.assertTrue(sheet.room.winfo_ismapped())
        sheet.cancel()

    def sheet_for_duplicates(self):
        self.pick_album()
        self.ui.selection_bar.buttons["传到 iPod"].invoke()
        self.sheet().start()
        self.settle(lambda: len(self.tracks()) == 3)
        self.ui._transfer_done()
        panel = self.ui.local_panel
        panel.picked = [panel.library.albums()[0].key]
        panel._selection_changed()
        return self.open(1024)


if __name__ == "__main__":
    unittest.main()
