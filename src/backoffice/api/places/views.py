from rest_framework import generics
from rest_framework.exceptions import NotFound

from api.places.serializers import PlaceSerializer
from locations.models import Tag
from places.models import Place


class PlaceListByTagView(generics.ListAPIView):
    serializer_class = PlaceSerializer

    def get_queryset(self):
        tag_id = self.kwargs.get("tag_id")
        if not Tag.objects.visible_to(self.request.user).filter(id=tag_id).exists():
            raise NotFound()
        return Place.objects.filter(tag__id=tag_id).order_by("-hours_spent")
