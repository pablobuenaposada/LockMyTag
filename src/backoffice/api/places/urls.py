from django.urls import path

from api.places.views import PlaceListByTagView

urlpatterns = [
    path("<uuid:tag_id>", PlaceListByTagView.as_view(), name="places-by-tag"),
]
