from django.db import models
from django_extensions.db.models import TimeStampedModel

from locations.models import Tag


class Place(TimeStampedModel):
    """
    Somewhere a tag is considered safe. Most are learned from where the tag
    spends its time; the rest are added by hand in the admin.
    """

    class Source(models.TextChoices):
        LEARNED = "learned", "Learned"
        MANUAL = "manual", "Manual"

    tag = models.ForeignKey(Tag, related_name="places", on_delete=models.CASCADE)
    label = models.CharField(
        max_length=64, blank=True, default="", help_text="e.g. Home, Office"
    )
    latitude = models.FloatField(help_text="center latitude")
    longitude = models.FloatField(help_text="center longitude")
    radius = models.IntegerField(help_text="in meters")
    is_safe = models.BooleanField(
        default=True,
        help_text="Untick if the tag spends time here but it should not count as safe",
    )
    source = models.CharField(
        max_length=8, choices=Source.choices, default=Source.MANUAL
    )
    # What the learner saw, so you can judge whether a place is real.
    # Manual places leave them empty.
    hours_spent = models.FloatField(default=0)
    days_seen = models.IntegerField(default=0)
    first_seen = models.DateTimeField(null=True, blank=True)
    last_seen = models.DateTimeField(null=True, blank=True)

    @property
    def is_customised(self):
        """Edited by a person, so relearning must not throw it away."""
        return bool(self.label) or not self.is_safe

    @property
    def google_maps_url(self):
        return f"https://www.google.com/maps?q={self.latitude},{self.longitude}"

    def __str__(self):
        return f"{self.label or 'Place'} ({self.tag.name})"
