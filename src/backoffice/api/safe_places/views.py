from rest_framework import generics
from rest_framework.exceptions import NotFound

from api.safe_places.serializers import SafePlaceSerializer
from locations.models import Tag
from safe_places.models import SafePlace


class SafePlaceListByTagView(generics.ListAPIView):
    serializer_class = SafePlaceSerializer

    def get_queryset(self):
        tag_id = self.kwargs.get("tag_id")
        if not Tag.objects.visible_to(self.request.user).filter(id=tag_id).exists():
            raise NotFound()
        # Most time spent first, so a tag's home leads its list
        return SafePlace.objects.filter(tag__id=tag_id).order_by("-hours_spent")
