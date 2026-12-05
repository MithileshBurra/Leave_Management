from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("sign-out/", views.sign_out, name="sign_out"),
    path("account/", views.account, name="account"),
    path("account/recover/", auth_views.PasswordResetView.as_view(
        template_name="recover.html", email_template_name="recovery_email.txt",
        subject_template_name="recovery_subject.txt",
    ), name="password_reset"),
    path("account/recover/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="recovery_sent.html",
    ), name="password_reset_done"),
    path("account/reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="reset_password.html", success_url=reverse_lazy("password_reset_complete"),
    ), name="password_reset_confirm"),
    path("account/reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="reset_complete.html",
    ), name="password_reset_complete"),
    path("apply/", views.apply, name="apply"),
    path("requests/", views.requests, name="requests"),
    path("request/<int:pk>/", views.detail, name="detail"),
    path("request/<int:pk>/attachment/", views.attachment, name="attachment"),
    path("notifications/", views.notifications, name="notifications"),
    path("notifications/count/", views.notification_count, name="notification_count"),
    path("teams/<int:pk>/", views.team_detail, name="team"),
    path("teams/<int:pk>/edit/", views.edit_team, name="edit_team"),
    path("teams/<int:pk>/add/", views.add_staff, name="add_staff"),
    path("people/<int:pk>/", views.profile, name="profile"),
    path("people/<int:pk>/edit/", views.edit_staff, name="edit_staff"),
    path("people/<int:pk>/access/", views.staff_access, name="staff_access"),
    path("reports/", views.reports, name="reports"),
    path("export/", views.export, name="export"),
    path("demo-clock/", views.demo_clock, name="demo_clock"),
    path("leave-preview/", views.leave_preview, name="leave_preview"),
]
