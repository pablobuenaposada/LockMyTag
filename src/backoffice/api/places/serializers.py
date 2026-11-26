from rest_framework import serializers

from places.models import Place


class PlaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Place
        fields = (
            "id",
            "label",
            "latitude",
            "longitude",
            "radius",
            "is_safe",
            "source",
            "hours_spent",
            "days_seen",
            "first_seen",
            "last_seen",
        )
