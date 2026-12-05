from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.validators import UnicodeUsernameValidator

from .models import Category, Role, Staff, Team


class LeaveForm(forms.Form):
    category = forms.ChoiceField(label="Leave type", choices=Category.choices)
    start = forms.DateField(label="Start date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    end = forms.DateField(label="End date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Briefly describe the reason for your leave"}))
    attachment = forms.FileField(required=False, widget=forms.ClearableFileInput(attrs={"accept": ".pdf,.png,.jpg,.jpeg,.txt"}))

    def clean_attachment(self):
        attachment = self.cleaned_data.get("attachment")
        if attachment and (attachment.size > 5 * 1024 * 1024 or
                           Path(attachment.name).suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg", ".txt"}):
            raise forms.ValidationError("Choose a PDF, PNG, JPG, or text file up to 5 MB.")
        return attachment

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if start and end and not 0 <= (end - start).days < 366:
            self.add_error("end", "Choose an end date on or after the start, within 366 calendar days.")
        return data


class StaffForm(forms.ModelForm):
    first_name = forms.CharField(max_length=60)
    last_name = forms.CharField(max_length=60)
    email = forms.EmailField(label="Account email")
    sap_id = forms.RegexField(label="SAP ID", regex=r"^[0-9]+$", max_length=20,
                              widget=forms.TextInput(attrs={"inputmode": "numeric"}),
                              error_messages={"invalid": "Enter the numeric SAP ID."})
    password = forms.CharField(label="Initial password", min_length=12, max_length=128, strip=False,
                               widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                               help_text="Use at least 12 characters.")

    class Meta:
        model = Staff
        fields = ["sap_id", "first_name", "last_name", "email", "designation", "team_lead",
                  "senior_specialist", "password"]

    def __init__(self, *args, team, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["password"].required = False
            self.fields["password"].label = "New password"
            self.fields["password"].help_text = "Leave blank to keep the current password."
        if self.instance.role == Role.LEAD:
            self.fields.pop("team_lead")
        else:
            self.fields["team_lead"].queryset = Staff.objects.select_related("user").filter(
                team=team, role=Role.LEAD, user__is_active=True
            ).order_by("user__first_name", "user__last_name")
            self.fields["team_lead"].empty_label = "Use the team's default lead"

    def clean_email(self):
        email = self.cleaned_data["email"]
        users = get_user_model().objects.filter(email__iexact=email)
        if users.exclude(pk=self.instance.user_id).exists():
            raise forms.ValidationError("An account already uses this email address.")
        return email


class UsernameForm(forms.Form):
    username = forms.CharField(label="New username", max_length=150, validators=[UnicodeUsernameValidator()])
    current_password = forms.CharField(strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.initial["username"] = user.username

    def clean_current_password(self):
        password = self.cleaned_data["current_password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("Enter your current password.")
        return password

    def clean_username(self):
        username = self.cleaned_data["username"]
        if get_user_model().objects.filter(username__iexact=username).exclude(pk=self.user.pk).exists():
            raise forms.ValidationError("This username is already in use.")
        return username


class TeamForm(forms.ModelForm):
    class Meta:
        model = Team
        fields = ["name", "emoji", "summary"]
