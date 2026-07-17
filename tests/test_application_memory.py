import os
import tempfile
import unittest

from application_memory import get_answer_for_question, store_answer


class ApplicationMemoryTests(unittest.TestCase):
    def test_store_and_retrieve_answer(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = os.path.join(temp_dir, "answers.csv")
            store_answer("What is your notice period?", "30 days", csv_path=csv_path)
            self.assertEqual("30 days", get_answer_for_question("What is your notice period?", csv_path=csv_path))

    def test_normalizes_question_text_for_reuse(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = os.path.join(temp_dir, "answers.csv")
            store_answer("What is your current CTC?", "18 LPA", csv_path=csv_path)
            self.assertEqual("18 LPA", get_answer_for_question("what is your current ctc", csv_path=csv_path))
