import datetime

import pytest
from django.utils import timezone
from model_bakery import baker

from locations.models import Tag, TagLocation
from places.learning import (
    cluster_stays,
    distance_meters,
    find_places,
    find_stays,
    learn_all_places,
    learn_places,
)
from places.models import Place

HOME = (41.0, 2.0)
WORK = (41.05, 2.05)  # about 7 km away
NEAR_HOME = (41.0009, 2.0)  # about 100 m from home
START = timezone.make_aware(datetime.datetime(2026, 10, 1, 20, 0))


def at(spot, start, hours, every_minutes=30):
    """Reports for a tag sitting at one spot."""
    count = int(hours * 60 / every_minutes) + 1
    return [
        (*spot, start + datetime.timedelta(minutes=every_minutes * i))
        for i in range(count)
    ]


def nights_at_home(nights, start=START, hours=10):
    points = []
    for night in range(nights):
        points += at(HOME, start + datetime.timedelta(days=night), hours)
    return points


class TestDistanceMeters:
    def test_same_point(self):
        assert distance_meters(*HOME, *HOME) == 0

    def test_a_thousandth_of_a_degree_of_latitude(self):
        assert distance_meters(41.0, 2.0, 41.001, 2.0) == pytest.approx(111.2, 0.01)


class TestFindStays:
    def test_sitting_still_is_one_stay(self):
        stays = find_stays(at(HOME, START, hours=2))

        assert len(stays) == 1
        assert stays[0].duration == datetime.timedelta(hours=2)
        assert (stays[0].latitude, stays[0].longitude) == pytest.approx(HOME)

    def test_moving_starts_a_new_stay(self):
        stays = find_stays(
            at(HOME, START, hours=1)
            + at(WORK, START + datetime.timedelta(hours=2), hours=1)
        )

        assert [(s.latitude, s.longitude) for s in stays] == [
            pytest.approx(HOME),
            pytest.approx(WORK),
        ]

    def test_a_single_report_is_a_stay_of_no_time(self):
        stays = find_stays([(*HOME, START)])

        assert len(stays) == 1
        assert stays[0].duration == datetime.timedelta()

    def test_a_long_silence_only_counts_up_to_the_cap(self, settings):
        settings.PLACES_MAX_GAP_HOURS = 3
        points = [
            (*HOME, START),
            (*HOME, START + datetime.timedelta(hours=10)),
        ]

        assert find_stays(points)[0].duration == datetime.timedelta(hours=3)

    def test_days_only_count_when_there_was_a_report(self):
        points = [
            (*HOME, START),
            (*HOME, START + datetime.timedelta(days=6)),
        ]

        assert len(find_stays(points)[0].days) == 2


class TestClusterStays:
    def test_stays_at_the_same_spot_are_one_cluster(self):
        stays = find_stays(
            at(HOME, START, hours=2)
            + at(NEAR_HOME, START + datetime.timedelta(days=1), hours=2)
        )

        clusters = cluster_stays(stays)

        assert len(clusters) == 1
        assert clusters[0].duration == datetime.timedelta(hours=4)

    def test_stays_far_apart_are_separate(self):
        stays = find_stays(
            at(HOME, START, hours=2)
            + at(WORK, START + datetime.timedelta(days=1), hours=2)
        )

        assert len(cluster_stays(stays)) == 2

    def test_a_tight_cluster_still_gets_the_minimum_radius(self, settings):
        settings.PLACES_MIN_RADIUS_METERS = 100
        clusters = cluster_stays(find_stays(at(HOME, START, hours=2)))

        assert clusters[0].radius == 100


class TestFindPlaces:
    def test_a_spot_returned_to_on_several_days_is_a_place(self):
        places = find_places(nights_at_home(3))

        assert len(places) == 1
        assert (places[0].latitude, places[0].longitude) == pytest.approx(HOME)

    def test_a_long_visit_on_too_few_days_is_not(self):
        assert find_places(at(WORK, START, hours=20)) == []

    def test_brief_stops_on_many_days_are_not(self, settings):
        settings.PLACES_MIN_HOURS = 2
        points = []
        for day in range(5):
            start = START + datetime.timedelta(days=day)
            points += at(WORK, start, hours=0.25)
            points += at(HOME, start + datetime.timedelta(hours=1), hours=10)

        assert [(place.latitude, place.longitude) for place in find_places(points)] == [
            pytest.approx(HOME)
        ]

    def test_short_stops_alone_never_make_a_place(self, settings):
        settings.PLACES_MIN_HOURS = 0
        points = []
        for day in range(5):
            start = START + datetime.timedelta(days=day)
            points += at(WORK, start, hours=0.1)
            points += at(HOME, start + datetime.timedelta(hours=1), hours=10)

        assert [(place.latitude, place.longitude) for place in find_places(points)] == [
            pytest.approx(HOME)
        ]

    def test_short_visits_to_a_place_count_as_days_but_not_hours(self):
        points = nights_at_home(3, hours=1)
        for day in range(3, 8):
            start = START + datetime.timedelta(days=day)
            # Find My catching a single report of the visit
            points += [(*WORK, start), (*HOME, start + datetime.timedelta(hours=1))]

        (place,) = find_places(points)

        (without_short_visits,) = find_places(nights_at_home(3, hours=1))
        assert place.duration == without_short_visits.duration
        assert len(place.days) == 8

    def test_a_route_travelled_every_day_is_not(self):
        points = []
        for day in range(10):
            start = START + datetime.timedelta(days=day)
            # Every five minutes, a kilometre further along
            points += [
                (41.0 + 0.01 * i, 2.0, start + datetime.timedelta(minutes=5 * i))
                for i in range(12)
            ]

        assert find_places(points) == []


def make_locations(tag, points):
    TagLocation.objects.bulk_create(
        TagLocation(tag=tag, latitude=lat, longitude=lon, timestamp=timestamp)
        for lat, lon, timestamp in points
    )


@pytest.mark.django_db
class TestLearnPlaces:
    @pytest.fixture(autouse=True)
    def setup(self):
        self.tag = baker.make(Tag, places_enabled=True)
        self.now = START + datetime.timedelta(days=10)

    def test_learns_a_place(self):
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        place = Place.objects.get(tag=self.tag)
        assert place.source == Place.Source.LEARNED
        assert place.is_safe
        assert (place.latitude, place.longitude) == pytest.approx(HOME)
        # Ten hours a night, plus the silence between nights: nothing says the
        # tag left, so each gap counts, up to the cap
        assert place.hours_spent == 5 * 10 + 4 * 3
        assert place.days_seen == 6  # the last night runs into a sixth morning

    def test_ignores_history_older_than_the_lookback(self, settings):
        settings.PLACES_LOOKBACK_DAYS = 30
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert not Place.objects.exists()

    def test_relearning_updates_the_same_place(self):
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)
        before = Place.objects.get()

        make_locations(
            self.tag, nights_at_home(2, start=START + datetime.timedelta(days=5))
        )
        learn_places(self.tag, now=self.now)

        after = Place.objects.get()
        assert after.pk == before.pk
        assert after.hours_spent > before.hours_spent

    def test_a_place_no_longer_visited_is_forgotten(self, settings):
        settings.PLACES_LOOKBACK_DAYS = 30
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert not Place.objects.exists()

    @pytest.mark.parametrize("edit", [{"label": "Home"}, {"is_safe": False}])
    def test_a_place_someone_edited_is_kept(self, settings, edit):
        settings.PLACES_LOOKBACK_DAYS = 30
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)
        Place.objects.update(**edit)

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert Place.objects.filter(**edit).exists()

    def test_a_manual_place_is_left_alone(self):
        manual = baker.make(
            Place,
            tag=self.tag,
            source=Place.Source.MANUAL,
            latitude=HOME[0],
            longitude=HOME[1],
            radius=200,
        )
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        # Not duplicated by a learned place on top of it, and not changed
        assert list(Place.objects.all()) == [manual]
        manual.refresh_from_db()
        assert manual.hours_spent == 0

    def test_only_tags_with_places_enabled_learn(self):
        other = baker.make(Tag, places_enabled=False)
        make_locations(self.tag, nights_at_home(5))
        make_locations(other, nights_at_home(5))

        learn_all_places(now=self.now)

        assert set(Place.objects.values_list("tag", flat=True)) == {self.tag.pk}
