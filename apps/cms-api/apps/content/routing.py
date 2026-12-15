"""Routes exported for the CMS 0.2 contract and never mounted by this module."""

from dmr.routing import Router, path

from apps.content.views import (
    ContentCollectionController,
    ContentDashboardController,
    ContentDeadlineController,
    ContentDetailController,
    ContentStatusHistoryController,
    ContentTransitionController,
    GuestAuthorCollectionController,
    GuestAuthorDetailController,
    RubricCollectionController,
    StaffCollectionController,
)

content_contract_router = Router(
    "api/v1/",
    [
        path("contents/", ContentCollectionController.as_view(), name="content-collection-contract"),
        path("contents/dashboard/", ContentDashboardController.as_view(), name="content-dashboard-contract"),
        path(
            "contents/<uuid:content_id>/deadline/",
            ContentDeadlineController.as_view(),
            name="content-deadline-contract",
        ),
        path(
            "contents/<uuid:content_id>/transitions/",
            ContentTransitionController.as_view(),
            name="content-transitions-contract",
        ),
        path(
            "contents/<uuid:content_id>/status-history/",
            ContentStatusHistoryController.as_view(),
            name="content-status-history-contract",
        ),
        path("contents/<uuid:content_id>/", ContentDetailController.as_view(), name="content-detail-contract"),
        path("rubrics/", RubricCollectionController.as_view(), name="rubrics-contract"),
        path("staff/", StaffCollectionController.as_view(), name="staff-contract"),
        path("guest-authors/", GuestAuthorCollectionController.as_view(), name="guest-authors-contract"),
        path(
            "guest-authors/<uuid:guest_id>/",
            GuestAuthorDetailController.as_view(),
            name="guest-author-detail-contract",
        ),
    ],
)
