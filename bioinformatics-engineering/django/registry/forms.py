from django import forms

from .models import Sample


class SampleForm(forms.ModelForm):
    class Meta:
        model = Sample
        fields = ["description"]
        labels = {"description": "Описание образца"}
        widgets = {"description": forms.Textarea(attrs={"rows": 5, "maxlength": 2000})}

    # Проверяем длину на сервере, поскольку ограничение HTML-поля можно обойти.
    def clean_description(self):
        description = self.cleaned_data["description"]
        if len(description) > 2000:
            raise forms.ValidationError("Допустимо не более 2000 символов.")
        return description
