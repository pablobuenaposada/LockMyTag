from django.core.exceptions import ValidationError
from django.db import models
from django_extensions.db.models import TimeStampedModel

from locations.models import Tag
from safe_places.utils import distance_meters


class SafePlace(TimeStampedModel):
    """
    Somewhere a tag is considered safe. Most are learned from where the tag
    spends its time; the rest are added by hand in the admin.
    """

    class Source(models.TextChoices):
        LEARNED = "learned", "Learned"
        MANUAL = "manual", "Manual"

    tag = models.ForeignKey(Tag, related_name="safe_places", on_delete=models.CASCADE)
    label = models.CharField(
        max_length=64, blank=True, default="", help_text="e.g. Home, Office"
    )
    latitude = models.FloatField(help_text="center latitude")
    longitude = models.FloatField(help_text="center longitude")
    radius = models.IntegerField(help_text="in meters")
    active = models.BooleanField(
        default=False,
        help_text="Tick once you have checked the tag is safe here: only active places count as safe",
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

    def distance_to(self, other):
        return distance_meters(
            self.latitude, self.longitude, other.latitude, other.longitude
        )

    def contains(self, latitude, longitude):
        return (
            distance_meters(self.latitude, self.longitude, latitude, longitude)
            <= self.radius
        )

    def overlaps(self, other):
        """Circles that merely touch do not overlap."""
        return self.distance_to(other) < self.radius + other.radius

    def overlapping(self):
        """This tag's other safe places that overlap this one. Other tags'
        places never count: two tags can both be safe at the same spot."""
        others = SafePlace.objects.filter(tag_id=self.tag_id)
        if self.pk:
            # exclude self, otherwise editing a place overlaps with itself
            others = others.exclude(pk=self.pk)
        return [other for other in others if self.overlaps(other)]

    def clean(self):
        super().clean()
        # only run custom validation if the circle and its tag are present
        if (
            self.tag_id is None
            or self.latitude is None
            or self.longitude is None
            or self.radius is None
        ):
            return
        if overlapping := self.overlapping():
            names = ", ".join(str(other) for other in overlapping)
            raise ValidationError(
                f"Overlaps another safe place of the same tag: {names}"
            )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    @property
    def google_maps_url(self):
        return f"https://www.google.com/maps?q={self.latitude},{self.longitude}"

    def __str__(self):
        return f"{self.label or 'Safe place'} ({self.tag.name})"
