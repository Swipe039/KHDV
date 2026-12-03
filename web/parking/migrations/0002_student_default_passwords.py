from django.conf import settings
from django.contrib.auth.hashers import is_password_usable, make_password
from django.db import migrations


def set_student_default_passwords(apps, schema_editor):
    Student = apps.get_model("parking", "Student")
    User = apps.get_model(*settings.AUTH_USER_MODEL.split(".", 1))
    alias = schema_editor.connection.alias
    student_codes = Student.objects.using(alias).values_list("student_code", flat=True)
    users = User.objects.using(alias).filter(
        username__in=student_codes, is_staff=False, is_superuser=False
    )
    for user in users.iterator():
        if not is_password_usable(user.password):
            user.password = make_password(user.username)
            user.save(using=alias, update_fields=["password"])


class Migration(migrations.Migration):
    dependencies = [
        ("parking", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(set_student_default_passwords, migrations.RunPython.noop),
    ]
