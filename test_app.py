"""
test_app.py - smoke tests for the Streamlit screen (no browser needed)

Run:  python -m unittest test_app -v

Streamlit's AppTest runs app.py in memory, so we can click buttons and check
what is shown.
"""

import unittest

from streamlit.testing.v1 import AppTest


def new_app():
    app = AppTest.from_file("app.py", default_timeout=60)
    app.run()
    return app


class TestApp(unittest.TestCase):

    def test_page_loads_without_error(self):
        app = new_app()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "QueueWise – Tối ưu thời gian nghỉ giữa các tiết học")

    def test_search_with_enough_time_shows_results(self):
        app = new_app()
        app.number_input[0].set_value(60)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("địa điểm phù hợp" in s.value for s in app.success))

    def test_search_with_tiny_break_shows_required_message(self):
        app = new_app()
        app.number_input[0].set_value(5)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Không có địa điểm nào đáp ứng đủ thời gian nghỉ hiện tại." in e.value
                            for e in app.error))

    def test_weekend_shows_no_data_warning(self):
        app = new_app()
        app.selectbox[3].set_value("Saturday")   # selectbox order: campus, class, class, weekday, category
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Chưa có dữ liệu" in w.value for w in app.warning))


if __name__ == "__main__":
    unittest.main(verbosity=2)
