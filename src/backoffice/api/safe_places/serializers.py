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
            "active",
            "source",
            "hours_spent",
            "days_seen",
            "first_seen",
            "last_seen",
        )


class SafePlaceActiveSerializer(serializers.ModelSerializer):
    """The one thing the map may change: everything else is the learner's, or
    the admin's."""

    class Meta:
        model = SafePlace
        fields = ("id", "active")
        read_only_fields = ("id",)

    def validate(self, attrs):
        # A PATCH skips required fields, and without this one there is nothing
        # to do
        if "active" not in attrs:
            raise serializers.ValidationError({"active": "This field is required."})
        return attrs
