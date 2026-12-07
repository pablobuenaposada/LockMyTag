from django.urls import path

from api.safe_places.views import SafePlaceListByTagView

urlpatterns = [
    path("<uuid:tag_id>", SafePlaceListByTagView.as_view(), name="safe-places-by-tag"),
]
