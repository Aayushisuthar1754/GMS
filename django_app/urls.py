from django.contrib import admin
from django.urls import path

from parking import views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", views.landing, name="landing"),
    path("search/", views.search, name="search"),
    path("parking/<str:parking_id>/", views.parking_detail, name="parking_detail"),
    path("parking/<str:parking_id>/availability/", views.parking_availability, name="parking_availability"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("my-bookings/", views.my_bookings, name="my_bookings"),
    path("admin-dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("signup/", views.signup_view, name="signup"),
    path("verify-email/<str:token>/", views.verify_email_view, name="verify_email"),
    path("resend-verification/", views.resend_verification_view, name="resend_verification"),
    path("forgot-password/", views.forgot_password_view, name="forgot_password"),
    path("reset-password/<str:token>/", views.reset_password_view, name="reset_password"),
    path("profile/", views.profile, name="profile"),
    path("not-found/", views.not_found, name="not_found"),
]

handler404 = "parking.views.not_found"
