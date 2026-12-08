import pytest
from django.core.exceptions import ValidationError
from model_bakery import baker

from locations.models import Tag
from safe_places.models import SafePlace

HOME = (41.0, 2.0)


def place(tag, latitude, longitude, radius=100, **fields):
    return baker.prepare(
        SafePlace,
        tag=tag,
        latitude=latitude,
        longitude=longitude,
        radius=radius,
        **fields,
    )


@pytest.mark.django_db
class TestSafePlaceOverlap:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag)
        self.home = place(self.tag, *HOME)
        self.home.save()

    def test_overlapping_the_same_tag_is_refused(self):
        # About 110 m apart with 100 m radii
        with pytest.raises(ValidationError, match="Overlaps another safe place"):
            place(self.tag, HOME[0] + 0.001, HOME[1]).save()

    def test_the_same_spot_for_another_tag_is_fine(self):
        place(baker.make(Tag), *HOME).save()

        assert SafePlace.objects.count() == 2

    def test_far_enough_apart_is_fine(self):
        # About 220 m apart with 100 m radii
        place(self.tag, HOME[0] + 0.002, HOME[1]).save()

        assert SafePlace.objects.count() == 2

    def test_an_inactive_place_still_counts(self):
        self.home.active = False
        self.home.save()

        with pytest.raises(ValidationError):
            place(self.tag, *HOME).save()

    def test_editing_a_place_does_not_overlap_itself(self):
        self.home.radius = 150
        self.home.label = "Home"
        self.home.save()

        self.home.refresh_from_db()
        assert (self.home.radius, self.home.label) == (150, "Home")

    def test_growing_into_a_neighbour_is_refused(self):
        neighbour = place(self.tag, HOME[0] + 0.002, HOME[1])
        neighbour.save()

        self.home.radius = 150
        with pytest.raises(ValidationError):
            self.home.save()


class TestSafePlaceContains:
    def test_inside_and_outside(self):
        place = SafePlace(latitude=HOME[0], longitude=HOME[1], radius=100)

        assert place.contains(HOME[0] + 0.0008, HOME[1])  # about 90 m
        assert not place.contains(HOME[0] + 0.001, HOME[1])  # about 110 m
