"""S9: the album grid at any window width, and the title bar in either theme."""
import gc
import sys
from types import SimpleNamespace
import unittest

import album_grid
import app
import theme


def albums(n):
    return [SimpleNamespace(key=f"a{i}", title=f"专辑 {i}", artist="艺人", tracks=[object()] * 3) for i in range(n)]


def columns(grid):
    """The x of each column of covers as drawn."""
    canvas = grid.canvas
    return sorted({round(canvas.coords(f"img{i}")[0]) for i in range(len(grid.cards))})


class WindowFit(unittest.TestCase):
    def setUp(self):
        window = app.TkinterDnD.Tk()

        def cleanup():
            try:
                for timer in window.tk.call("after", "info"):
                    window.tk.call("after", "cancel", timer)
            except Exception:
                pass
            if window.winfo_exists():
                window.destroy()
            gc.collect()
        self.addCleanup(cleanup)
        self.addCleanup(theme.use, theme.CURRENT)
        self.window = window

    def grid(self):
        px = theme.scaler(self.window)
        theme.apply(self.window, px)
        grid = album_grid.AlbumGrid(self.window, px, read_cover=lambda album, side: None, on_open=lambda album: None)
        grid.pack(fill="both", expand=True)
        return grid, px

    def size(self, width):
        self.window.geometry(f"{width}x600+28000+28000")
        self.window.update()

    def test_a_narrow_window_keeps_three_columns_and_a_wide_one_gains_more(self):
        grid, px = self.grid()
        grid.show(albums(12), reset=True)
        sizes = {}
        for width in (px(460), px(620), px(820), px(1100)):
            self.size(width)
            grid.draw()
            xs = columns(grid)
            sizes[width] = (len(xs), grid.side)
            # The gaps between covers keep their width; the covers grow or shrink to fill the row. A cover's side
            # is a multiple of 4, so the few pixels left over widen the gaps a little.
            gaps = {round(b - a - grid.side) for a, b in zip(xs, xs[1:])}
            self.assertTrue(all(px(album_grid.GAP) - 1 <= g <= px(album_grid.GAP) + 8 for g in gaps), (width, gaps))
        counts = [n for n, _ in sizes.values()]
        self.assertEqual(counts[0], 3)
        self.assertEqual(counts, sorted(counts))
        self.assertGreater(counts[-1], 3)
        for n, side in sizes.values():
            self.assertGreaterEqual(side, px(album_grid.SMALLEST))
            self.assertEqual(side % 4, 0)

    def test_covers_follow_the_new_size(self):
        grid, px = self.grid()
        self.size(px(700))
        grid.show(albums(4), reset=True)
        self.window.update()
        before = grid.side
        self.assertEqual(grid._blank("专辑 0")[1].width(), before)
        self.size(px(1000))
        grid.draw()
        self.assertNotEqual(grid.side, before)
        # Placeholders and the plain tile are made again at the new size, and a cover read at the old size is
        # not shown.
        self.assertEqual(grid._blank("专辑 0")[1].width(), grid.side)
        self.assertEqual(grid._plain().width(), grid.side)
        from PIL import Image
        grid.cover_queue.put((grid.cover_gen, 0, "a0", Image.new("RGB", (before, before))))
        grid.cover_wanted.add("a0")
        grid.timer = None
        grid._poll()
        self.window.after(120)
        self.window.update()
        self.assertNotIn("a0", grid.covers)

    def test_the_smallest_window_shows_three_albums_a_row(self):
        ui = app.App(self.window)
        self.window.geometry("1x1+28000+28000")  # the window keeps its least size
        ui.view = "local"
        ui.render(keep_view=True)
        ui.local_panel.set_mode("albums")
        self.window.update()
        self.assertEqual(self.window.winfo_width(), self.window.minsize()[0])
        grid = ui.local_panel.grid_box
        for frame in (ui.local_panel.list_box, ui.local_panel.empty):  # an empty library shows its own page
            frame.grid_remove()
        grid.grid(row=0, column=0, sticky="nsew")
        self.window.update()
        grid.show(albums(7), reset=True)
        self.window.update()
        grid.draw()
        self.assertEqual(len(columns(grid)), 3)

    @unittest.skipUnless(sys.platform == "darwin", "the title bar's appearance is set on macOS")
    def test_title_bars_follow_the_theme(self):
        px = theme.scaler(self.window)
        for name, look in (("dark", "darkaqua"), ("light", "aqua")):
            theme.use(name)
            theme.apply(self.window, px)
            theme.title_bar(self.window)
            self.assertEqual(self.window.tk.call("::tk::unsupported::MacWindowStyle", "appearance", self.window), look)
            dialog = app.tk.Toplevel(self.window)
            dialog.geometry("+28000+28000")
            self.window.update()  # a dialog follows as soon as it is shown
            self.assertEqual(dialog.tk.call("::tk::unsupported::MacWindowStyle", "appearance", dialog), look)
            dialog.destroy()


if __name__ == "__main__":
    unittest.main()
