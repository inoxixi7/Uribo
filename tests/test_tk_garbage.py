import gc
import unittest
import weakref

import app


class TkThreadGarbageTests(unittest.TestCase):
    """Cyclic garbage holding Tk objects must be freed on the Tk thread, never by a worker that happens to allocate."""

    def setUp(self):
        self.addCleanup(gc.enable)

    def test_the_app_turns_automatic_collection_off(self):
        window = app.TkinterDnD.Tk()
        self.addCleanup(lambda: (window.destroy(), gc.collect()))
        window.withdraw()
        app.App(window)
        self.assertFalse(gc.isenabled())

    def test_collect_garbage_frees_cycles_once_they_are_due(self):
        gc.disable()
        gc.collect()

        class Node:
            pass

        freed = []
        for _ in range(gc.get_threshold()[0] + 10):
            node = Node()
            node.self = node
        probe = Node()
        probe.self = probe
        ref = weakref.ref(probe, lambda _: freed.append(True))
        del probe, node
        self.assertIsNotNone(ref())  # nothing ran it yet
        app.collect_garbage()
        self.assertEqual(freed, [True])


if __name__ == "__main__":
    unittest.main()
