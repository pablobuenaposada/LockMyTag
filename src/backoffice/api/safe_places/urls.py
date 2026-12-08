from django.urls import path

from api.safe_places.views import SafePlaceListByTagView, SafePlaceUpdateView

urlpatterns = [
    path("<uuid:tag_id>", SafePlaceListByTagView.as_view(), name="safe-places-by-tag"),
    path(
        "place/<int:pk>",
        SafePlaceUpdateView.as_view(),
        name="safe-place",
    ),
]
