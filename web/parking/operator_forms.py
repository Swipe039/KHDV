from django import forms


class SetupForm(forms.Form):
    capacity = forms.IntegerField(
        label="Sức chứa mỗi ca (C)", min_value=0, max_value=100000,
        widget=forms.NumberInput(attrs={"class": "input"}),
    )
    registration_deadline = forms.DateTimeField(
        label="Hạn chót đăng ký (giờ Việt Nam)",
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%dT%H:%M:%S"],
        widget=forms.DateTimeInput(
            format="%Y-%m-%dT%H:%M", attrs={"class": "input", "type": "datetime-local"}
        ),
    )
    random_seed = forms.IntegerField(
        label="Hạt giống ngẫu nhiên (seed)", min_value=-(2**31), max_value=2**31 - 1,
        widget=forms.NumberInput(attrs={"class": "input"}),
    )


class TimetableUploadForm(forms.Form):
    timetable = forms.FileField(
        label="File thời khóa biểu CSV",
        widget=forms.ClearableFileInput(attrs={"class": "input", "accept": ".csv,text/csv"}),
    )

    def clean_timetable(self):
        uploaded = self.cleaned_data["timetable"]
        if uploaded.size > 2 * 1024 * 1024:
            raise forms.ValidationError("File CSV tối đa 2 MB.")
        return uploaded
