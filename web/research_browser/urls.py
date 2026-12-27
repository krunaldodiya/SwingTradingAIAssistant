from __future__ import annotations

from django.urls import path

from . import views

urlpatterns = [
    path("", views.home_view, name="home"),
    path("login", views.login_view, name="login"),
    path("logout", views.logout_view, name="logout"),
    path("api/me", views.api_me, name="api-me"),
    path("api/session/latest", views.api_session_latest, name="api-session-latest"),
    path("api/session/<str:session_id>", views.api_session, name="api-session"),
    path("session/<str:session_id>/", views.session_view, name="session"),
    path(
        "session/<str:session_id>/stocks/<str:symbol>/",
        views.stock_view,
        name="stock",
    ),
]
