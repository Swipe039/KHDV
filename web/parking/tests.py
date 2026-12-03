import io
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Config, ParkingRequest, SessionBlock, Student
from .services import get_config, import_timetable, register_student_choices


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class OperatorWorkflowTests(TestCase):
    def setUp(self):
        users = get_user_model()
        self.staff = users.objects.create_user(username="operator", is_staff=True)
        self.config = get_config()
        import_timetable(io.StringIO(
            "student_id,day,order\n00000001,T2,1\n00000001,T2,2\n"
            "00000002,T2,1\n00000002,T2,2\n"
        ))
        self.student = users.objects.get(username="00000001")
        self.client.force_login(self.staff)

    def test_operator_pages_require_staff_and_anonymous_users_go_to_login(self):
        for name in ("setup", "schedule", "students"):
            with self.subTest(page=name):
                path = reverse(f"operator:{name}")
                self.assertEqual(Client().get(path).status_code, 302)
                student_client = Client()
                student_client.force_login(self.student)
                self.assertEqual(student_client.get(path).status_code, 403)
                self.assertEqual(self.client.get(path).status_code, 200)

    def test_root_routes_each_role_to_its_own_subsite(self):
        self.assertRedirects(self.client.get("/"), reverse("operator:setup"))
        self.client.force_login(self.student)
        self.assertRedirects(self.client.get("/"), reverse("student:overview"))

    def test_setup_saves_timezone_aware_configuration(self):
        deadline = timezone.localtime(timezone.now() + timedelta(days=2)).replace(second=0, microsecond=0)
        response = self.client.post(reverse("operator:setup"), {
            "action": "save", "capacity": "5", "random_seed": "7",
            "registration_deadline": deadline.strftime("%Y-%m-%dT%H:%M"),
        })
        self.assertRedirects(response, reverse("operator:setup"))
        config = get_config()
        self.assertEqual(config.capacity, 5)
        self.assertEqual(config.random_seed, 7)
        self.assertEqual(config.registration_deadline, deadline)
        self.assertTrue(timezone.is_aware(config.registration_deadline))

    def test_invalid_configuration_does_not_partially_save(self):
        original_capacity = get_config().capacity
        response = self.client.post(reverse("operator:setup"), {
            "action": "save", "capacity": "-1", "random_seed": "7",
            "registration_deadline": "not-a-date",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(get_config().capacity, original_capacity)

    def test_csv_upload_groups_consecutive_sessions_and_provisions_accounts(self):
        source = SimpleUploadedFile("timetable.csv", (
            "student_id,day,order\n00000003,T3,1\n00000003,T3,2\n00000003,T3,4\n"
        ).encode(), content_type="text/csv")
        response = self.client.post(reverse("operator:setup"), {"action": "import", "timetable": source})
        self.assertRedirects(response, reverse("operator:setup"))
        blocks = SessionBlock.objects.filter(student_id="00000003").order_by("start_session__order_in_day")
        self.assertEqual(list(blocks.values_list("length", flat=True)), [2, 1])
        account = get_user_model().objects.get(username="00000003")
        self.assertFalse(account.is_staff)
        self.assertTrue(account.check_password("00000003"))

    def test_malformed_csv_preserves_existing_timetable(self):
        original_ids = list(SessionBlock.objects.values_list("pk", flat=True))
        source = SimpleUploadedFile("bad.csv", b"student_id,day,order\nBAD,T2,no\n")
        response = self.client.post(reverse("operator:setup"), {"action": "import", "timetable": source})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["upload_form"].errors)
        self.assertEqual(list(SessionBlock.objects.values_list("pk", flat=True)), original_ids)
        self.assertFalse(Student.objects.filter(pk="BAD").exists())

    def test_run_before_deadline_or_publish_before_solving_is_rejected(self):
        for action in ("run", "publish"):
            with self.subTest(action=action):
                response = self.client.post(reverse("operator:schedule"), {"action": action})
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["run_error"])
                self.assertEqual(get_config().schedule_state, "idle")

    def test_real_solver_run_and_publication_respect_capacity(self):
        for student in Student.objects.all():
            user = get_user_model().objects.get(username=student.pk)
            register_student_choices(user, list(student.session_blocks.values_list("pk", flat=True)))
        Config.objects.filter(pk=1).update(capacity=1, registration_deadline=timezone.now() - timedelta(seconds=1))
        response = self.client.post(reverse("operator:schedule"), {"action": "run"})
        self.assertRedirects(response, reverse("operator:schedule"))
        config = get_config()
        self.assertEqual(config.schedule_state, "ready")
        self.assertEqual(config.metrics["granted_blocks"], 1)
        self.assertEqual(config.metrics["denied_blocks"], 1)
        self.assertEqual(ParkingRequest.objects.filter(permit_status="granted").count(), 1)
        self.assertTrue(ParkingRequest.objects.filter(permit_status="denied").exclude(reason="").exists())
        self.assertRedirects(
            self.client.post(reverse("operator:schedule"), {"action": "publish"}),
            reverse("operator:schedule"),
        )
        self.assertEqual(get_config().schedule_state, "published")

    def test_reset_unpublishes_results_and_allows_rerun_with_new_seed(self):
        schedule_url = reverse("operator:schedule")
        setup_url = reverse("operator:setup")
        result_url = reverse("student:result")
        student_client = Client()
        student_client.force_login(self.student)
        block_ids = SessionBlock.objects.filter(student_id=self.student.username).values_list("pk", flat=True)
        register_student_choices(self.student, block_ids)
        registrations = list(ParkingRequest.objects.order_by("pk").values_list(
            "session_block_id", "wants_motorbike", "submitted_at"
        ))
        deadline = timezone.localtime(timezone.now() - timedelta(minutes=1)).replace(second=0, microsecond=0)
        Config.objects.filter(pk=1).update(capacity=1, registration_deadline=deadline)
        self.assertRedirects(self.client.post(schedule_url, {"action": "run"}), schedule_url)
        self.assertRedirects(self.client.post(schedule_url, {"action": "publish"}), schedule_url)
        self.assertContains(student_client.get(result_url), "Lịch gửi xe cá nhân")
        self.assertContains(self.client.get(setup_url), "Đặt lại xếp lịch")

        self.assertRedirects(self.client.post(schedule_url, {"action": "reset"}), setup_url)

        config = get_config()
        self.assertEqual(config.schedule_state, "idle")
        self.assertEqual(config.metrics, {})
        self.assertIsNone(config.computed_at)
        self.assertIsNone(config.published_at)
        self.assertEqual(config.registration_deadline, deadline)
        self.assertEqual(config.capacity, 1)
        self.assertEqual(list(ParkingRequest.objects.order_by("pk").values_list(
            "session_block_id", "wants_motorbike", "submitted_at"
        )), registrations)
        self.assertFalse(ParkingRequest.objects.exclude(permit_status="pending", reason="").exists())
        self.assertContains(student_client.get(result_url), "Kết quả chưa được công bố")

        self.assertRedirects(self.client.post(setup_url, {
            "action": "save", "capacity": "1", "random_seed": "123",
            "registration_deadline": deadline.strftime("%Y-%m-%dT%H:%M"),
        }), setup_url)
        self.assertEqual(get_config().random_seed, 123)
        self.assertRedirects(self.client.post(schedule_url, {"action": "run"}), schedule_url)
        self.assertEqual(get_config().schedule_state, "ready")

    def test_reset_is_rejected_while_running_or_by_a_student(self):
        schedule_url = reverse("operator:schedule")
        Config.objects.filter(pk=1).update(schedule_state="running")
        response = self.client.post(schedule_url, {"action": "reset"})
        self.assertContains(response, "Chỉ có thể đặt lại sau khi bộ giải đã hoàn tất.")
        self.assertEqual(get_config().schedule_state, "running")

        Config.objects.filter(pk=1).update(schedule_state="published")
        self.client.force_login(self.student)
        self.assertEqual(self.client.post(schedule_url, {"action": "reset"}).status_code, 403)
        self.assertEqual(get_config().schedule_state, "published")

    def test_admin_mutations_require_csrf_and_known_action(self):
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.staff)
        self.assertEqual(protected.post(reverse("operator:schedule"), {"action": "run"}).status_code, 403)
        self.assertEqual(protected.post(reverse("operator:schedule"), {"action": "reset"}).status_code, 403)
        self.assertEqual(protected.post(reverse("operator:setup"), {"action": "save"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("operator:schedule"), {"action": "unknown"}).status_code, 400)
