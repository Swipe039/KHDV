from django import forms
from django.conf import settings
from django.contrib.auth import authenticate


class StudentLoginForm(forms.Form):
    student_id = forms.CharField(
        label="Mã sinh viên / tài khoản quản trị",
        max_length=150,
        widget=forms.TextInput(attrs={
            "class": "input",
            "autocomplete": "username",
            "autocapitalize": "none",
            "spellcheck": "false",
        }),
        error_messages={
            "required": "Nhập mã sinh viên hoặc tài khoản quản trị.",
            "max_length": "Tên tài khoản quá dài.",
        },
    )
    password = forms.CharField(
        label="Mật khẩu",
        strip=False,
        help_text="Mật khẩu ban đầu của sinh viên là mã sinh viên. Quản trị viên dùng mật khẩu riêng.",
        widget=forms.PasswordInput(attrs={
            "class": "input",
            "autocomplete": "current-password",
        }),
        error_messages={"required": "Nhập mật khẩu."},
    )

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.user = None
        if settings.KHDV_PRODUCTION:
            self.fields["password"].help_text = ""

    def clean(self):
        cleaned_data = super().clean()
        username = cleaned_data.get("student_id")
        password = cleaned_data.get("password")
        if username and password:
            self.user = authenticate(self.request, username=username, password=password)
            if self.user is None:
                raise forms.ValidationError(
                    "Mã đăng nhập hoặc mật khẩu không đúng.",
                    code="invalid_login",
                )
        return cleaned_data
