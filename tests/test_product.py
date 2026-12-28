import unittest

from pydantic import ValidationError

from clientops.product import Feedback


class ProductFeedback(unittest.TestCase):
    def test_input_policy(self):
        example = dict(category="setup", rating=5, message="  Useful guide  ")
        self.assertEqual(Feedback(**example).message, "Useful guide")
        for fields in [
            {"rating": 0},
            {"rating": 6},
            {"rating": True},
            {"message": "   "},
            {"message": "token=example"},
            {"message": "x" * 1001},
            {"category": "misc"},
            {"tenant": "north"},
            {"reviewed_at": "today"},
        ]:
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                Feedback(**(example | fields))
