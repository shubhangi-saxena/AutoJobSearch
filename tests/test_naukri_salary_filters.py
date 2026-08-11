import unittest

from naukri_apply import (
    build_next_search_url,
    looks_like_apply_button_text,
    parse_salary_bounds_lpa,
    salary_range_matches_selection,
)


class NaukriSalaryFilterTests(unittest.TestCase):
    def test_parse_salary_bounds_lpa_handles_plain_ranges(self):
        self.assertEqual((25.0, 50.0), parse_salary_bounds_lpa("25-50"))
        self.assertEqual((50.0, 75.0), parse_salary_bounds_lpa("50-75 LPA"))

    def test_looks_like_apply_button_text_recognizes_apply_variants(self):
        self.assertTrue(looks_like_apply_button_text("Apply"))
        self.assertTrue(looks_like_apply_button_text("Apply Now"))
        self.assertTrue(looks_like_apply_button_text("Apply on company site"))
        self.assertFalse(looks_like_apply_button_text("View details"))

    def test_salary_range_matches_selection_avoids_lower_bands(self):
        self.assertTrue(salary_range_matches_selection("25-50 Lakhs", [(25.0, 50.0)]))
        self.assertTrue(salary_range_matches_selection("50-75 Lakhs", [(50.0, 75.0)]))
        self.assertFalse(salary_range_matches_selection("15-25 Lakhs", [(25.0, 50.0)]))

    def test_build_next_search_url_handles_page_suffix(self):
        self.assertEqual(
            "https://www.naukri.com/python-jobs-2?jobAge=1",
            build_next_search_url("https://www.naukri.com/python-jobs?jobAge=1", 2),
        )
        self.assertEqual(
            "https://www.naukri.com/python-jobs-3?jobAge=1",
            build_next_search_url("https://www.naukri.com/python-jobs-2?jobAge=1", 3),
        )

    def test_build_next_search_url_updates_query_page_numbers(self):
        self.assertEqual(
            "https://www.naukri.com/python-jobs?page=3&jobAge=1",
            build_next_search_url("https://www.naukri.com/python-jobs?page=2&jobAge=1", 3),
        )
