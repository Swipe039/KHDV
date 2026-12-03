"""Database and solver integration tests, run with Django's test runner."""

from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from .models import Config, ParkingRequest, Session, SessionBlock, Student, TimetableEntry
from .services import (
    build_solve_input,
    dashboard_data,
    execute_schedule,
    get_config,
    import_timetable,
    publish_schedule,
    register_student_choices,
    update_configuration,
)


TIMETABLE = """student_id,day,order
00000001,T2,1
00000001,T2,2
00000001,T2,4
00000001,T3,1
00000002,T2,1
00000002,T2,2
"""


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class ParkingServicesTests(TestCase):
    def setUp(self):
        import_timetable(StringIO(TIMETABLE))
        self.config = get_config()
        self.config.registration_deadline = timezone.now() + timedelta(hours=1)
        self.config.capacity = 1
        self.config.save()
        self.user = get_user_model().objects.get(username="00000001")
        self.other_user = get_user_model().objects.get(username="00000002")
        self.own_blocks = list(
            SessionBlock.objects.filter(student_id=self.user.username)
            .select_related("start_session", "end_session")
            .order_by("start_session__weekday", "start_session__order_in_day")
        )
        self.other_block = SessionBlock.objects.get(student_id=self.other_user.username)

    def close_registration(self):
        self.config.registration_deadline = timezone.now() - timedelta(seconds=1)
        self.config.save(update_fields=["registration_deadline"])

    def test_import_groups_only_contiguous_same_day_sessions_and_provisions_accounts(self):
        self.assertEqual(Student.objects.count(), 2)
        self.assertEqual(TimetableEntry.objects.count(), 6)
        self.assertEqual(SessionBlock.objects.count(), 4)
        self.assertEqual(ParkingRequest.objects.count(), 4)
        self.assertEqual(
            [
                (block.start_session.weekday, block.start_session.order_in_day,
                 block.end_session.order_in_day, block.length)
                for block in self.own_blocks
            ],
            [(1, 1, 2, 2), (1, 4, 4, 1), (2, 1, 1, 1)],
        )
        self.assertFalse(self.user.is_staff)
        self.assertTrue(self.user.check_password(self.user.username))
        self.assertTrue(all(model._meta.managed for model in (
            Student, Session, TimetableEntry, SessionBlock, ParkingRequest, Config
        )))

    def test_import_keeps_passwords_already_set_on_student_accounts(self):
        self.user.set_password("my-existing-password")
        self.user.save(update_fields=["password"])
        self.other_user.set_unusable_password()
        self.other_user.save(update_fields=["password"])

        import_timetable(StringIO(TIMETABLE))

        self.user.refresh_from_db()
        self.other_user.refresh_from_db()
        self.assertTrue(self.user.check_password("my-existing-password"))
        self.assertFalse(self.user.check_password(self.user.username))
        self.assertTrue(self.other_user.check_password(self.other_user.username))

    def test_invalid_import_does_not_change_existing_timetable_or_create_accounts(self):
        before = list(SessionBlock.objects.values_list("pk", "student_id", "length"))
        invalid = "student_id,day,order\n00000003,T2,1\n00000004,T2,invalid\n"

        with self.assertRaises(ValueError):
            import_timetable(StringIO(invalid))

        self.assertEqual(list(SessionBlock.objects.values_list("pk", "student_id", "length")), before)
        self.assertEqual(Student.objects.count(), 2)
        self.assertFalse(get_user_model().objects.filter(username="00000003").exists())

    def test_reimport_cannot_silently_discard_a_submitted_registration(self):
        register_student_choices(self.user, [str(self.own_blocks[0].pk)])

        with self.assertRaises((ValueError, RuntimeError)):
            import_timetable(StringIO("student_id,day,order\n00000003,T2,1\n"))

        self.assertEqual(SessionBlock.objects.count(), 4)
        self.assertTrue(ParkingRequest.objects.get(session_block=self.own_blocks[0]).wants_motorbike)

    def test_choices_are_saved_by_whole_block_and_can_be_changed_before_deadline(self):
        selected = self.own_blocks[0]
        self.assertEqual(register_student_choices(self.user, [str(selected.pk)]), 1)
        request = ParkingRequest.objects.get(session_block=selected)
        self.assertTrue(request.wants_motorbike)
        self.assertIsNotNone(request.submitted_at)
        self.assertEqual(selected.length, 2)
        self.assertFalse(ParkingRequest.objects.get(session_block=self.other_block).wants_motorbike)

        self.assertEqual(register_student_choices(self.user, []), 0)
        request.refresh_from_db()
        self.assertFalse(request.wants_motorbike)

    def test_foreign_or_invalid_block_ids_reject_the_entire_submission(self):
        for selected in (
            [str(self.own_blocks[0].pk), str(self.other_block.pk)],
            [str(self.own_blocks[0].pk), "not-a-block-id"],
            [str(self.own_blocks[0].pk), "999999999"],
        ):
            with self.subTest(selected=selected), self.assertRaises(ValueError):
                register_student_choices(self.user, selected)

        self.assertFalse(ParkingRequest.objects.filter(wants_motorbike=True).exists())
        self.assertFalse(ParkingRequest.objects.exclude(submitted_at=None).exists())

    def test_deadline_is_inclusive_and_late_submissions_do_not_change_choices(self):
        deadline = timezone.now()
        self.config.registration_deadline = deadline
        self.config.save(update_fields=["registration_deadline"])
        with patch("parking.services.timezone.now", return_value=deadline):
            register_student_choices(self.user, [str(self.own_blocks[0].pk)])

        with patch("parking.services.timezone.now", return_value=deadline + timedelta(microseconds=1)):
            with self.assertRaises((ValueError, RuntimeError)):
                register_student_choices(self.user, [])

        self.assertTrue(ParkingRequest.objects.get(session_block=self.own_blocks[0]).wants_motorbike)

    def test_solver_input_contains_only_selected_blocks_with_database_identifiers(self):
        register_student_choices(self.user, [str(self.own_blocks[0].pk)])
        solve_input = build_solve_input(self.config)

        self.assertEqual(solve_input.capacity, 1)
        self.assertEqual(solve_input.seed, self.config.random_seed)
        self.assertEqual(len(solve_input.blocks), 1)
        block = solve_input.blocks[0]
        self.assertEqual(block.block_id, str(self.own_blocks[0].pk))
        self.assertEqual(block.student_id, self.user.username)
        self.assertEqual(block.sessions, ("T1-1", "T1-2"))

    def test_running_before_deadline_is_rejected_without_invoking_the_solver(self):
        with patch("parking.services.solve") as solve:
            with self.assertRaises((ValueError, RuntimeError)):
                execute_schedule()
        solve.assert_not_called()
        self.assertEqual(get_config().schedule_state, "idle")

    def test_duplicate_run_and_configuration_changes_are_rejected(self):
        self.close_registration()
        for state in ("running", "ready", "published"):
            with self.subTest(state=state):
                Config.objects.filter(pk=self.config.pk).update(schedule_state=state)
                with patch("parking.services.solve") as solve:
                    with self.assertRaises((ValueError, RuntimeError)):
                        execute_schedule()
                solve.assert_not_called()
                with self.assertRaises((ValueError, RuntimeError)):
                    update_configuration(5, timezone.now() + timedelta(hours=1), 42)

    def test_actual_solver_persists_feasible_decisions_and_explicit_publication(self):
        register_student_choices(self.user, [str(self.own_blocks[0].pk)])
        register_student_choices(self.other_user, [str(self.other_block.pk)])
        self.close_registration()

        result = execute_schedule()

        self.assertEqual(result.schedule_state, "ready")
        selected = ParkingRequest.objects.filter(wants_motorbike=True)
        self.assertEqual(selected.filter(permit_status="granted").count(), 1)
        self.assertEqual(selected.filter(permit_status="denied").count(), 1)
        self.assertTrue(selected.get(permit_status="denied").reason)
        self.assertEqual(
            ParkingRequest.objects.filter(wants_motorbike=False, permit_status="not_requested").count(), 2
        )
        self.assertEqual(result.metrics["granted_blocks"], 1)
        self.assertEqual(result.metrics["denied_blocks"], 1)
        self.assertIsNone(result.published_at)
        demand = dashboard_data()["demand"]
        self.assertTrue(demand)
        self.assertTrue(all(row["granted"] <= row["capacity"] for row in demand))

        published = publish_schedule()
        self.assertEqual(published.schedule_state, "published")
        self.assertIsNotNone(published.published_at)
        self.assertEqual(publish_schedule().published_at, published.published_at)

    def test_publication_without_a_completed_solve_is_rejected(self):
        with self.assertRaises((ValueError, RuntimeError)):
            publish_schedule()
        self.assertEqual(get_config().schedule_state, "idle")

    def test_solver_failure_releases_running_state_without_partial_decisions(self):
        register_student_choices(self.user, [str(self.own_blocks[0].pk)])
        self.close_registration()

        with patch("parking.services.solve", side_effect=RuntimeError("solver unavailable")):
            with self.assertRaises(RuntimeError):
                execute_schedule()

        config = get_config()
        self.assertEqual(config.schedule_state, "idle")
        self.assertTrue(config.last_error)
        self.assertFalse(ParkingRequest.objects.filter(permit_status__in=["granted", "denied"]).exists())

    def test_demo_command_refuses_to_overwrite_imported_students(self):
        with self.assertRaises(CommandError):
            call_command("load_demo", stdout=StringIO())
        self.assertEqual(Student.objects.count(), 2)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class DemoDataTests(TestCase):
    def test_demo_has_competing_requests_and_safe_idempotent_reload(self):
        call_command("load_demo", students=80, seed=42, closed=True, stdout=StringIO())
        self.assertEqual(Student.objects.count(), 80)
        admin = get_user_model().objects.get(username="admin")
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.has_usable_password())
        self.assertFalse(admin.check_password("admin"))
        self.assertTrue(get_user_model().objects.get(username="00000001").check_password("00000001"))

        config = execute_schedule()

        self.assertGreater(config.metrics["granted_blocks"], 0)
        self.assertGreater(config.metrics["denied_blocks"], 0)
        self.assertTrue(config.metrics["feasible"])
        before = list(ParkingRequest.objects.values_list("pk", "permit_status"))
        call_command("load_demo", students=80, seed=42, stdout=StringIO())
        self.assertEqual(list(ParkingRequest.objects.values_list("pk", "permit_status")), before)
        self.assertEqual(get_config().schedule_state, "ready")
        self.assertEqual(get_user_model().objects.get(pk=admin.pk).password, admin.password)
