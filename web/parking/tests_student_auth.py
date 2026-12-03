"""Student authentication, registration ownership and publication workflow."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.auth import SESSION_KEY, authenticate, get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Config, ParkingRequest, Session, SessionBlock, Student, TimetableEntry


@override_settings(DEBUG=True)
class StudentWorkflowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="00000001", password=None)
        cls.other_user = get_user_model().objects.create_user(username="00000002", password=None)
        cls.staff = get_user_model().objects.create_user(username="admin", password=None, is_staff=True)
        cls.student = Student.objects.create(student_code=cls.user.username, full_name="Sinh viên Một")
        cls.other_student = Student.objects.create(student_code=cls.other_user.username, full_name="Sinh viên Hai")
        cls.monday_one = Session.objects.create(weekday=1, order_in_day=1)
        cls.monday_two = Session.objects.create(weekday=1, order_in_day=2)
        cls.wednesday_one = Session.objects.create(weekday=3, order_in_day=1)
        cls.first_block = SessionBlock.objects.create(
            student=cls.student, start_session=cls.monday_one, end_session=cls.monday_two, length=2
        )
        cls.second_block = SessionBlock.objects.create(
            student=cls.student, start_session=cls.wednesday_one, end_session=cls.wednesday_one, length=1
        )
        cls.other_block = SessionBlock.objects.create(
            student=cls.other_student, start_session=cls.monday_one, end_session=cls.monday_two, length=2
        )
        for block in (cls.first_block, cls.second_block, cls.other_block):
            ParkingRequest.objects.create(session_block=block, wants_motorbike=False)
        for session in (cls.monday_one, cls.monday_two, cls.wednesday_one):
            TimetableEntry.objects.create(student=cls.student, session=session)
        TimetableEntry.objects.create(student=cls.other_student, session=cls.monday_one)
        cls.config = Config.objects.create(
            pk=1, capacity=1, random_seed=42,
            registration_deadline=timezone.now() + timedelta(days=1),
        )

    def sign_in(self, username=None, client=None, **extra):
        return (client or self.client).post(
            reverse("login"), {"student_id": username or self.user.username, **extra}
        )

    def test_login_form_has_no_password_and_does_not_provision_accounts(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="student_id"')
        self.assertContains(response, "csrfmiddlewaretoken")
        self.assertNotContains(response, 'type="password"')
        user_count = get_user_model().objects.count()
        response = self.sign_in("99999999")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(get_user_model().objects.count(), user_count)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_code_backend_only_responds_to_explicit_code_login(self):
        self.assertIsNone(authenticate(username=self.user.username, password="wrong"))
        self.assertEqual(
            authenticate(username=self.user.username, account_code_login=True), self.user
        )
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.assertIsNone(authenticate(username=self.user.username, account_code_login=True))

    def test_code_login_cannot_bypass_passwords_or_grant_superuser_access(self):
        self.staff.set_password("operator-password")
        self.staff.save(update_fields=["password"])
        self.assertIsNone(authenticate(username=self.staff.username, account_code_login=True))
        self.assertEqual(authenticate(username=self.staff.username, password="operator-password"), self.staff)
        self.staff.set_unusable_password()
        self.staff.is_superuser = True
        self.staff.save(update_fields=["password", "is_superuser"])
        self.assertIsNone(authenticate(username=self.staff.username, account_code_login=True))

    @override_settings(DEBUG=False)
    def test_code_login_is_disabled_outside_demo_mode(self):
        self.assertIsNone(authenticate(username=self.user.username, account_code_login=True))

    def test_login_keeps_leading_zeros_rotates_session_and_uses_django_auth(self):
        session = self.client.session
        session["visitor"] = "before-login"
        session.save()
        old_cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        response = self.sign_in(" 00000001 ")
        self.assertRedirects(response, reverse("student:overview"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
        self.assertNotEqual(self.client.cookies[settings.SESSION_COOKIE_NAME].value, old_cookie)
        self.assertEqual(response.wsgi_request.user.username, self.user.username)

    def test_role_destinations_and_staff_access_to_student_pages(self):
        response = self.sign_in(self.staff.username)
        self.assertRedirects(response, reverse("operator:setup"), fetch_redirect_response=False)
        response = self.client.get(reverse("student:registrations"))
        self.assertRedirects(response, reverse("operator:setup"), fetch_redirect_response=False)

    def test_all_personal_subpages_require_login(self):
        for page in ("overview", "timetable", "registrations", "result"):
            with self.subTest(page=page):
                path = reverse(f"student:{page}")
                response = self.client.get(path)
                self.assertEqual(response.status_code, 302)
                self.assertEqual(urlsplit(response.url).path, reverse("login"))
                self.assertEqual(parse_qs(urlsplit(response.url).query)["next"], [path])

    def test_safe_return_destination_and_rejection_of_external_or_auth_pages(self):
        path = reverse("student:registrations")
        response = self.sign_in(next=path)
        self.assertRedirects(response, path)
        for destination in ("https://example.org/", "//example.org/", "dang-nhap/", reverse("login"), reverse("student:logout")):
            with self.subTest(destination=destination):
                response = self.sign_in(client=Client(), next=destination)
                self.assertRedirects(response, reverse("student:overview"))

    def test_personal_data_comes_only_from_authenticated_username(self):
        self.sign_in()
        for page in ("overview", "timetable", "registrations", "result"):
            with self.subTest(page=page):
                response = self.client.get(reverse(f"student:{page}"), {"student_id": self.other_user.username})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["student"]["student_id"], self.user.username)
                self.assertNotContains(response, self.other_user.username)
                self.assertNotContains(response, self.other_student.full_name)
        response = self.client.get(reverse("student:registrations"))
        self.assertEqual({row["id"] for row in response.context["registrations"]}, {self.first_block.pk, self.second_block.pk})

    def test_whole_block_yes_no_choices_are_saved(self):
        self.sign_in()
        response = self.client.post(reverse("student:registrations"), {
            f"block_{self.first_block.pk}": "yes",
            f"block_{self.second_block.pk}": "no",
        })
        self.assertRedirects(response, reverse("student:registrations"))
        self.assertTrue(ParkingRequest.objects.get(session_block=self.first_block).wants_motorbike)
        self.assertFalse(ParkingRequest.objects.get(session_block=self.second_block).wants_motorbike)
        self.assertFalse(ParkingRequest.objects.get(session_block=self.other_block).wants_motorbike)
        self.assertIsNotNone(ParkingRequest.objects.get(session_block=self.first_block).submitted_at)

    def test_foreign_block_or_invalid_radio_rejects_all_changes(self):
        self.sign_in()
        for values in (
            {"blocks": [str(self.first_block.pk), str(self.other_block.pk)]},
            {f"block_{self.first_block.pk}": "yes", f"block_{self.other_block.pk}": "no"},
            {f"block_{self.first_block.pk}": "invalid"},
        ):
            with self.subTest(values=values):
                response = self.client.post(reverse("student:registrations"), values)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["registration_error"])
                self.assertFalse(ParkingRequest.objects.filter(wants_motorbike=True).exists())

    def test_post_after_deadline_cannot_change_saved_choices(self):
        self.sign_in()
        Config.objects.filter(pk=1).update(registration_deadline=timezone.now() - timedelta(seconds=1))
        response = self.client.post(reverse("student:registrations"), {"blocks": [str(self.first_block.pk)]})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["registration_error"])
        self.assertFalse(ParkingRequest.objects.filter(wants_motorbike=True).exists())
        self.assertContains(response, "disabled")

    def test_unpublished_result_status_and_reason_do_not_leak(self):
        self.sign_in()
        ParkingRequest.objects.filter(session_block=self.first_block).update(
            wants_motorbike=True, permit_status="denied", reason="PRIVATE_UNPUBLISHED_REASON"
        )
        Config.objects.filter(pk=1).update(schedule_state="ready")
        response = self.client.get(reverse("student:result"))
        self.assertContains(response, "Kết quả chưa được công bố")
        self.assertNotContains(response, "PRIVATE_UNPUBLISHED_REASON")
        self.assertNotContains(response, "Không được duyệt")
        self.assertTrue(all(row["permit_status"] == "pending" for row in response.context["registrations"]))
        self.assertTrue(all(row["reason"] == "" for row in response.context["registrations"]))

    def test_published_result_shows_own_statuses_and_reasons(self):
        self.sign_in()
        ParkingRequest.objects.filter(session_block=self.first_block).update(
            wants_motorbike=True, permit_status="granted", reason="Đã duyệt toàn bộ block."
        )
        ParkingRequest.objects.filter(session_block=self.second_block).update(
            wants_motorbike=True, permit_status="denied", reason="Không đủ chỗ trong ca học."
        )
        ParkingRequest.objects.filter(session_block=self.other_block).update(
            wants_motorbike=True, permit_status="denied", reason="OTHER_STUDENT_PRIVATE_REASON"
        )
        Config.objects.filter(pk=1).update(schedule_state="published", published_at=timezone.now())
        response = self.client.get(reverse("student:result"))
        self.assertContains(response, "Được duyệt")
        self.assertContains(response, "Không được duyệt")
        self.assertContains(response, "Không đủ chỗ trong ca học.")
        self.assertNotContains(response, "OTHER_STUDENT_PRIVATE_REASON")

    def test_independent_students_keep_separate_sessions(self):
        self.sign_in()
        other = Client()
        self.sign_in(self.other_user.username, client=other)
        response = other.get(reverse("student:timetable"))
        self.assertEqual(response.context["student"]["student_id"], self.other_user.username)
        self.assertEqual(len(response.context["timetable"]), 1)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_logout_requires_post_and_invalidates_the_old_session(self):
        self.sign_in()
        old_cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        self.assertEqual(self.client.get(reverse("student:logout")).status_code, 405)
        response = self.client.post(reverse("student:logout"))
        self.assertRedirects(response, reverse("login"))
        replay = Client()
        replay.cookies[settings.SESSION_COOKIE_NAME] = old_cookie
        self.assertEqual(replay.get(reverse("student:overview")).status_code, 302)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_active_user_without_student_profile_cannot_access_student_data(self):
        user = get_user_model().objects.create_user(username="orphan", password=None)
        self.client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.get(reverse("student:overview"))
        self.assertRedirects(response, reverse("login"))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_registration_and_logout_keep_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(reverse("login"), {"student_id": self.user.username}).status_code, 403)
        client.force_login(self.user, backend="parking.backends.PreassignedAccountBackend")
        self.assertEqual(client.post(reverse("student:registrations"), {"blocks": [self.first_block.pk]}).status_code, 403)
        self.assertEqual(client.post(reverse("student:logout")).status_code, 403)
