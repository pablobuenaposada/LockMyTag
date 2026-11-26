import uuid

from django.conf import settings
from django.core.validators import MinLengthValidator
from django.db import models
from django_extensions.db.models import TimeStampedModel

from locations.validators import validate_empty


class TagQuerySet(models.QuerySet):
    def visible_to(self, user):
        """Tags a user is allowed to see. Superusers see everything."""
        if user.is_superuser:
            return self
        return self.filter(viewers=user)


class Tag(TimeStampedModel):
    id = models.UUIDField(
        default=uuid.uuid4, editable=False, unique=True, primary_key=True
    )
    name = models.CharField(max_length=255, help_text="Name for the AirTag")
    emoji = models.CharField(max_length=16, blank=True, default="")
    master_key = models.CharField(max_length=116, validators=[MinLengthValidator(116)])
    skn = models.CharField(max_length=44, validators=[MinLengthValidator(44)])
    sks = models.CharField(max_length=44, validators=[MinLengthValidator(44)])
    paired_at = models.DateTimeField()
    viewers = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="visible_tags",
        help_text="Users allowed to see this tag on the map",
    )
    places_enabled = models.BooleanField(
        default=False,
        verbose_name="learn safe places",
        help_text="Learn the places this tag usually sits at and treat them as safe",
    )

    objects = TagQuerySet.as_manager()

    def __str__(self):
        return f"Tag {self.name} {self.id}"

    def save(self, **kwargs):
        validate_empty(self.master_key)
        validate_empty(self.skn)
        validate_empty(self.sks)
        validate_empty(self.name)
        super().save(**kwargs)


class TagLocation(TimeStampedModel):
    class BatteryLevel(models.TextChoices):
        FULL = "full", "Full"
        MEDIUM = "medium", "Medium"
        LOW = "low", "Low"
        VERY_LOW = "very_low", "Very low"

    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)
    latitude = models.DecimalField(max_digits=10, decimal_places=7)
    longitude = models.DecimalField(max_digits=10, decimal_places=7)
    timestamp = models.DateTimeField()
    battery = models.CharField(
        max_length=8,
        choices=BatteryLevel.choices,
        null=True,
        blank=True,
        default=None,
    )

    @property
    def google_maps_url(self):
        return f"https://www.google.com/maps?q={self.latitude},{self.longitude}"

    class Meta:
        unique_together = (("tag", "latitude", "longitude", "timestamp"),)
        indexes = [
            models.Index(
                fields=["tag", "-timestamp"], name="taglocation_tag_timestamp_idx"
            ),
        ]
