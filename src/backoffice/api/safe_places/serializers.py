from rest_framework import serializers

from safe_places.models import SafePlace


class SafePlaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = SafePlace
        fields = (
            "id",
            "label",
            "latitude",
            "longitude",
            "radius",
            "ignored",
            "source",
            "hours_spent",
            "days_seen",
            "first_seen",
            "last_seen",
        )
