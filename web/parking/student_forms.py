from django import forms
from django.contrib.auth import authenticate


class StudentLoginForm(forms.Form):
    student_id = forms.CharField(
        label="Mã sinh viên",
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

    def __init__(self, *args, request=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.user = None

    def clean_student_id(self):
        username = self.cleaned_data["student_id"]
        self.user = authenticate(self.request, username=username, account_code_login=True)
        if self.user is None:
            raise forms.ValidationError(
                "Không tìm thấy tài khoản đang hoạt động. Hãy kiểm tra lại mã đăng nhập.",
                code="unknown_account",
            )
        return username
