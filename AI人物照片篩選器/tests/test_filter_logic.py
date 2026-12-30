import unittest
from app.main import person_is_main_subject


class FakeCoords:
    def __init__(self, values):
        self.values = values

    def tolist(self):
        return self.values


class FakeBox:
    def __init__(self, coords):
        self.xyxy = [FakeCoords(coords)]


class StrictModeTests(unittest.TestCase):
    def test_large_center_person_is_kept(self):
        self.assertTrue(person_is_main_subject([FakeBox([300, 100, 700, 900])], 1000, 1000))

    def test_tiny_corner_person_is_rejected(self):
        self.assertFalse(person_is_main_subject([FakeBox([5, 5, 25, 45])], 1000, 1000))

    def test_empty_detections_are_rejected(self):
        self.assertFalse(person_is_main_subject([], 1000, 1000))


if __name__ == "__main__":
    unittest.main()
