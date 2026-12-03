from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import Client, SimpleTestCase, override_settings
from django.urls import reverse


SAMPLE_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "samples"


@override_settings(SAMPLE_DATA_DIR=SAMPLE_DATA_DIR)
class ScheduleViewTests(SimpleTestCase):
    def test_get_shows_the_form_without_running_the_solver(self):
        with patch("parking.views.build_schedule_report") as build_report:
            response = self.client.get(reverse("schedule"))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["form"].is_bound)
        self.assertNotIn("report", response.context)
        self.assertContains(response, "csrfmiddlewaretoken")
        build_report.assert_not_called()

    def test_sample_post_renders_both_methods_and_respects_capacity(self):
        response = self.client.post(reverse("schedule"), {"capacity": "4", "seed": "0"})

        self.assertEqual(response.status_code, 200)
        report = response.context["report"]
        self.assertEqual(report["total_blocks"], 71)
        self.assertEqual(report["fair"]["granted"], 48)
        self.assertEqual(report["fair"]["denied"], 23)
        self.assertEqual(report["baseline"]["granted"], 47)
        self.assertEqual(len(report["blocks"]), 71)
        self.assertTrue(report["occupancy"])
        for row in report["occupancy"]:
            with self.subTest(session=row["session"]):
                self.assertLessEqual(row["fair"], 4)
                self.assertLessEqual(row["baseline"], 4)
        self.assertContains(response, "Block được duyệt")
        self.assertContains(response, "Chỉ số Jain")
        self.assertContains(response, "00000001:T2:2-4")

    def test_invalid_parameters_show_errors_without_running_the_solver(self):
        cases = (
            ({"capacity": "-1", "seed": "0"}, "capacity"),
            ({"capacity": "4", "seed": "khong-phai-so"}, "seed"),
        )
        for values, field in cases:
            with self.subTest(field=field), patch("parking.views.build_schedule_report") as build_report:
                response = self.client.post(reverse("schedule"), values)

                self.assertEqual(response.status_code, 200)
                self.assertNotIn("report", response.context)
                form = response.context["form"]
                self.assertTrue(form.has_error(field))
                self.assertContains(response, form.errors[field][0])
                self.assertEqual(form[field].value(), values[field])
                build_report.assert_not_called()

    def test_zero_capacity_denies_every_registered_block(self):
        response = self.client.post(reverse("schedule"), {"capacity": "0", "seed": "0"})

        self.assertEqual(response.status_code, 200)
        report = response.context["report"]
        self.assertEqual(report["fair"]["granted"], 0)
        self.assertEqual(report["fair"]["denied"], 71)
        self.assertEqual(report["baseline"]["granted"], 0)
        self.assertTrue(all(row["fair"] == row["baseline"] == 0 for row in report["occupancy"]))
        self.assertContains(response, "Chỉ số Jain")

    def test_empty_dataset_renders_without_a_solver_or_chart_error(self):
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "timetable.csv").write_text("student_id,day,order\n", encoding="utf-8")
            (path / "requests.csv").write_text("block_id,registration\n", encoding="utf-8")
            with self.settings(SAMPLE_DATA_DIR=path):
                response = self.client.post(reverse("schedule"), {"capacity": "4", "seed": "0"})

        self.assertEqual(response.status_code, 200)
        report = response.context["report"]
        self.assertEqual(report["total_blocks"], 0)
        self.assertEqual(report["total_students"], 0)
        self.assertEqual(report["fair"]["granted"], 0)
        self.assertEqual(report["baseline"]["granted"], 0)
        self.assertEqual(report["blocks"], [])
        self.assertEqual(report["occupancy"], [])
        self.assertNotContains(response, "NaN")

    def test_post_without_csrf_token_is_rejected_before_running_the_solver(self):
        client = Client(enforce_csrf_checks=True)
        with patch("parking.views.build_schedule_report") as build_report:
            response = client.post(reverse("schedule"), {"capacity": "4", "seed": "0"})

        self.assertEqual(response.status_code, 403)
        build_report.assert_not_called()
