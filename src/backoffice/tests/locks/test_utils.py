from decimal import Decimal

import pytest
from model_bakery import baker

from locations.models import Tag
from locks.models import Lock
from locks.utils import is_within_radius, where_safe
from safe_places.models import SafePlace


class TestIsWithinRadius:
    @pytest.mark.parametrize(
        "lat1, lon1, lat2, lon2, radius, expected",
        [
            (0, 0, 0, 0, 100, True),  # same point
            (0, 0, 0.0009, 0, 100, True),  # within radius
            (0, 0, 0.001, 0, 100, False),  # outside radius
            (
                51.5074,
                -0.1278,
                51.5075,
                -0.1279,
                15,
                True,
            ),  # London points within radius
            (
                51.5074,
                -0.1278,
                51.5075,
                -0.1279,
                13,
                False,
            ),  # London points outside radius
        ],
    )
    def test_success(self, lat1, lon1, lat2, lon2, radius, expected):
        assert is_within_radius(lat1, lon1, lat2, lon2, radius) == expected


HOME = (41.0, 2.0)
OFFICE = (41.05, 2.05)  # about 7 km away


@pytest.mark.django_db
class TestWhereSafe:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag)

    def lock(self, area=True):
        if area:
            return baker.make(
                Lock, tag=self.tag, latitude=HOME[0], longitude=HOME[1], radius=100
            )
        return baker.make(
            Lock, tag=self.tag, latitude=None, longitude=None, radius=None
        )

    def place(self, spot, tag=None, **fields):
        return baker.make(
            SafePlace,
            tag=tag or self.tag,
            latitude=spot[0],
            longitude=spot[1],
            radius=100,
            **fields,
        )

    def test_inside_the_lock_area(self):
        assert where_safe(self.lock(), *HOME) == "inside the lock area"

    def test_outside_everything(self):
        assert where_safe(self.lock(), *OFFICE) is None

    def test_outside_the_area_but_in_an_active_safe_place(self):
        self.place(OFFICE, active=True, label="Office")

        assert where_safe(self.lock(), *OFFICE) == "in safe place Office"

    def test_a_safe_place_without_a_label(self):
        self.place(OFFICE, active=True)

        assert where_safe(self.lock(), *OFFICE) == "in a safe place"

    def test_an_inactive_safe_place_does_not_count(self):
        self.place(OFFICE, active=False)

        assert where_safe(self.lock(), *OFFICE) is None

    def test_another_tags_safe_place_does_not_count(self):
        self.place(OFFICE, tag=baker.make(Tag), active=True)

        assert where_safe(self.lock(), *OFFICE) is None

    def test_a_lock_without_an_area_relies_on_safe_places(self):
        self.place(OFFICE, active=True, label="Office")
        lock = self.lock(area=False)

        assert where_safe(lock, *OFFICE) == "in safe place Office"
        # Not even where an area would have been
        assert where_safe(lock, *HOME) is None

    def test_a_lock_without_an_area_and_no_safe_places_is_never_safe(self):
        assert where_safe(self.lock(area=False), *HOME) is None

    def test_works_with_the_decimals_locations_are_stored_as(self):
        assert where_safe(self.lock(), Decimal("41.0"), Decimal("2.0")) is not None
