from django import forms


class ScheduleForm(forms.Form):
    capacity = forms.IntegerField(
        label="Sức chứa mỗi ca",
        initial=4,
        min_value=0,
        max_value=2**31 - 1,
        widget=forms.NumberInput(attrs={"class": "input"}),
        error_messages={
            "required": "Nhập sức chứa mỗi ca.",
            "invalid": "Nhập sức chứa bằng số nguyên.",
            "min_value": "Sức chứa phải từ 0 trở lên.",
            "max_value": "Sức chứa vượt giới hạn cho phép.",
        },
    )
    seed = forms.IntegerField(
        label="Seed",
        initial=0,
        required=False,
        widget=forms.NumberInput(attrs={"class": "input"}),
        error_messages={"invalid": "Nhập seed bằng số nguyên."},
    )

    def clean_seed(self):
        seed = self.cleaned_data["seed"]
        return 0 if seed is None else seed
