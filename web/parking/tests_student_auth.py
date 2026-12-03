"""Student authentication, registration ownership and publication workflow."""

from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.auth import BACKEND_SESSION_KEY, SESSION_KEY, get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import Config, ParkingRequest, Session, SessionBlock, Student, TimetableEntry


@override_settings(
    DEBUG=True,
    PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"],
)
class StudentWorkflowTests(TestCase):
    staff_password = "operator-password"

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="00000001", password="00000001")
        cls.other_user = get_user_model().objects.create_user(username="00000002", password="00000002")
        cls.staff = get_user_model().objects.create_user(
            username="admin", password=cls.staff_password, is_staff=True
        )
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

    def sign_in(self, username=None, password=None, client=None, **extra):
        username = self.user.username if username is None else username
        if password is None:
            password = self.staff_password if username.strip() == self.staff.username else username.strip()
        return (client or self.client).post(
            reverse("login"), {"student_id": username, "password": password, **extra}
        )

    def test_login_form_has_password_and_does_not_provision_accounts(self):
        response = self.client.get(reverse("login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="student_id"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, 'type="password"')
        self.assertContains(response, "csrfmiddlewaretoken")
        user_count = get_user_model().objects.count()
        response = self.sign_in("99999999")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertEqual(get_user_model().objects.count(), user_count)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_both_account_and_password_are_required(self):
        cases = (
            ({"student_id": self.user.username}, "password"),
            ({"password": self.user.username}, "student_id"),
        )
        for values, missing_field in cases:
            with self.subTest(missing_field=missing_field):
                response = self.client.post(reverse("login"), values)
                self.assertEqual(response.status_code, 200)
                self.assertIn(missing_field, response.context["form"].errors)
                self.assertNotIn(SESSION_KEY, self.client.session)

    def test_wrong_password_cannot_authenticate(self):
        response = self.sign_in(password="wrong-password")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_disabled_student_cannot_authenticate_with_correct_password(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        response = self.sign_in()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_staff_requires_its_own_password(self):
        for password in ("", self.staff.username, "wrong-password"):
            with self.subTest(password=password):
                client = Client()
                response = self.sign_in(self.staff.username, password=password, client=client)
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.context["form"].errors)
                self.assertNotIn(SESSION_KEY, client.session)
        response = self.sign_in(self.staff.username, password=self.staff_password)
        self.assertRedirects(response, reverse("operator:setup"), fetch_redirect_response=False)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.staff.pk))

    @override_settings(DEBUG=False)
    def test_correct_default_password_works_outside_demo_mode(self):
        response = self.sign_in()
        self.assertRedirects(response, reverse("student:overview"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))

    def test_login_keeps_leading_zeros_rotates_session_and_uses_django_auth(self):
        session = self.client.session
        session["visitor"] = "before-login"
        session.save()
        old_cookie = self.client.cookies[settings.SESSION_COOKIE_NAME].value
        response = self.sign_in(" 00000001 ")
        self.assertRedirects(response, reverse("student:overview"))
        self.assertEqual(self.client.session[SESSION_KEY], str(self.user.pk))
        self.assertEqual(
            self.client.session[BACKEND_SESSION_KEY], "django.contrib.auth.backends.ModelBackend"
        )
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
        user = get_user_model().objects.create_user(username="orphan", password="orphan-password")
        self.client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.get(reverse("student:overview"))
        self.assertRedirects(response, reverse("login"))
        self.assertNotIn(SESSION_KEY, self.client.session)

    def test_login_registration_and_logout_keep_csrf_protection(self):
        client = Client(enforce_csrf_checks=True)
        credentials = {"student_id": self.user.username, "password": self.user.username}
        self.assertEqual(client.post(reverse("login"), credentials).status_code, 403)
        client.get(reverse("login"))
        token = client.cookies[settings.CSRF_COOKIE_NAME].value
        response = self.sign_in(client=client, csrfmiddlewaretoken=token)
        self.assertRedirects(response, reverse("student:overview"))
        self.assertEqual(client.post(reverse("student:registrations"), {"blocks": [self.first_block.pk]}).status_code, 403)
        self.assertEqual(client.post(reverse("student:logout")).status_code, 403)
