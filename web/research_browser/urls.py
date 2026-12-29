from __future__ import annotations

from django.urls import path

from . import (
    evaluation_views,
    intelligence_views,
    job_views,
    market_data_views,
    portfolio_views,
    views,
    workspace_views,
)

urlpatterns = [
    path("", views.home_view, name="home"),
    path("login", views.login_view, name="login"),
    path("logout", views.logout_view, name="logout"),
    path("api/me", views.api_me, name="api-me"),
    path("api/session/latest", views.api_session_latest, name="api-session-latest"),
    path("api/session/<str:session_id>", views.api_session, name="api-session"),
    path("api/sessions", workspace_views.api_sessions, name="api-sessions"),
    path("api/compare", workspace_views.api_compare, name="api-compare"),
    path("sessions/", workspace_views.sessions_view, name="sessions"),
    path("session/<str:session_id>/", views.session_view, name="session"),
    path(
        "session/<str:session_id>/reports/",
        workspace_views.session_reports_view,
        name="session-reports",
    ),
    path(
        "session/<str:session_id>/stocks/<str:symbol>/",
        views.stock_view,
        name="stock",
    ),
    path("companies/<str:symbol>/", workspace_views.company_view, name="company"),
    path("compare/", workspace_views.compare_view, name="compare"),
    path("watchlists/", workspace_views.watchlists_view, name="watchlists"),
    path(
        "watchlists/<int:watchlist_id>/",
        workspace_views.watchlist_detail_view,
        name="watchlist-detail",
    ),
    path(
        "watchlists/<int:watchlist_id>/items/",
        workspace_views.watchlist_add_item_view,
        name="watchlist-add-item",
    ),
    path(
        "watchlists/<int:watchlist_id>/items/<str:symbol>/delete/",
        workspace_views.watchlist_remove_item_view,
        name="watchlist-remove-item",
    ),
    path(
        "watchlists/<int:watchlist_id>/delete/",
        workspace_views.watchlist_delete_view,
        name="watchlist-delete",
    ),
    path("status/", workspace_views.status_view, name="status"),
    path("coverage/", market_data_views.coverage_view, name="coverage"),
    path("query/", market_data_views.query_view, name="query"),
    path("api/coverage", market_data_views.api_coverage, name="api-coverage"),
    path("api/query", market_data_views.api_query, name="api-query"),
    path("jobs/", job_views.jobs_view, name="jobs"),
    path("jobs/<uuid:job_id>/", job_views.job_detail_view, name="job-detail"),
    path("api/jobs", job_views.api_jobs, name="api-jobs"),
    path("api/jobs/preview", job_views.api_job_preview, name="api-jobs-preview"),
    path("api/jobs/<uuid:job_id>", job_views.api_job_detail, name="api-job-detail"),
    path(
        "api/jobs/<uuid:job_id>/cancel",
        job_views.api_job_cancel,
        name="api-job-cancel",
    ),
    path("portfolio/", portfolio_views.portfolio_view, name="portfolio"),
    path("api/portfolio", portfolio_views.api_portfolio, name="api-portfolio"),
    path("backtests/", evaluation_views.backtests_view, name="backtests"),
    path(
        "backtests/<uuid:job_id>/",
        evaluation_views.backtest_detail_view,
        name="backtest-detail",
    ),
    path("paper/", evaluation_views.paper_view, name="paper"),
    path("api/backtests", evaluation_views.api_backtests, name="api-backtests"),
    path(
        "api/backtests/<uuid:job_id>",
        evaluation_views.api_backtest_detail,
        name="api-backtest-detail",
    ),
    path("api/paper", evaluation_views.api_paper, name="api-paper"),
    path(
        "exports/backtest/<uuid:job_id>/",
        evaluation_views.export_backtest_trades_view,
        name="export-backtest",
    ),
    path(
        "intelligence/",
        intelligence_views.intelligence_view,
        name="intelligence",
    ),
    path("monitoring/", intelligence_views.monitoring_view, name="monitoring"),
    path(
        "api/intelligence",
        intelligence_views.api_intelligence,
        name="api-intelligence",
    ),
    path(
        "api/monitoring",
        intelligence_views.api_monitoring,
        name="api-monitoring",
    ),
    path(
        "exports/session/<str:session_id>/",
        workspace_views.export_session_view,
        name="export-session",
    ),
    path(
        "exports/watchlist/<int:watchlist_id>/",
        workspace_views.export_watchlist_view,
        name="export-watchlist",
    ),
]
