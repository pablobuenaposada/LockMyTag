import datetime

import pytest
from django.utils import timezone
from model_bakery import baker

from locations.models import Tag, TagLocation
from safe_places import learning
from safe_places.learning import (
    cluster_stays,
    find_places,
    find_stays,
    learn_places,
)
from safe_places.models import SafePlace
from safe_places.utils import distance_meters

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

    def test_a_long_silence_only_counts_up_to_the_cap(self, monkeypatch):
        monkeypatch.setattr(learning, "MAX_GAP_HOURS", 3)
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

    def test_a_tight_cluster_still_gets_the_minimum_radius(self, monkeypatch):
        monkeypatch.setattr(learning, "MIN_RADIUS_METERS", 100)
        clusters = cluster_stays(find_stays(at(HOME, START, hours=2)))

        assert clusters[0].radius == 100


class TestFindPlaces:
    def test_a_spot_returned_to_on_several_days_is_a_place(self):
        places = find_places(nights_at_home(3))

        assert len(places) == 1
        assert (places[0].latitude, places[0].longitude) == pytest.approx(HOME)

    def test_a_long_visit_on_too_few_days_is_not(self):
        assert find_places(at(WORK, START, hours=20)) == []

    def test_brief_stops_on_many_days_are_not(self, monkeypatch):
        monkeypatch.setattr(learning, "MIN_HOURS", 2)
        points = []
        for day in range(5):
            start = START + datetime.timedelta(days=day)
            points += at(WORK, start, hours=0.25)
            points += at(HOME, start + datetime.timedelta(hours=1), hours=10)

        assert [(place.latitude, place.longitude) for place in find_places(points)] == [
            pytest.approx(HOME)
        ]

    def test_short_stops_alone_never_make_a_place(self, monkeypatch):
        monkeypatch.setattr(learning, "MIN_HOURS", 0)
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
        self.tag = baker.make(Tag)
        self.now = START + datetime.timedelta(days=10)

    def test_learns_a_place(self):
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        place = SafePlace.objects.get(tag=self.tag)
        assert place.source == SafePlace.Source.LEARNED
        # Not safe until someone ticks it
        assert not place.active
        assert (place.latitude, place.longitude) == pytest.approx(HOME)
        # Ten hours a night, plus the silence between nights: nothing says the
        # tag left, so each gap counts, up to the cap
        assert place.hours_spent == 5 * 10 + 4 * 3
        assert place.days_seen == 6  # the last night runs into a sixth morning

    def test_ignores_history_older_than_the_lookback(self, monkeypatch):
        monkeypatch.setattr(learning, "LOOKBACK_DAYS", 30)
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert not SafePlace.objects.exists()

    def test_relearning_updates_the_same_place(self):
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)
        before = SafePlace.objects.get()

        make_locations(
            self.tag, nights_at_home(2, start=START + datetime.timedelta(days=5))
        )
        learn_places(self.tag, now=self.now)

        after = SafePlace.objects.get()
        assert after.pk == before.pk
        assert after.hours_spent > before.hours_spent

    def test_a_place_no_longer_visited_is_forgotten(self, monkeypatch):
        monkeypatch.setattr(learning, "LOOKBACK_DAYS", 30)
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert not SafePlace.objects.exists()

    def test_an_active_place_is_kept(self, monkeypatch):
        monkeypatch.setattr(learning, "LOOKBACK_DAYS", 30)
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)
        SafePlace.objects.update(active=True)

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert SafePlace.objects.filter(active=True).exists()

    def test_a_label_does_not_keep_a_place(self, monkeypatch):
        monkeypatch.setattr(learning, "LOOKBACK_DAYS", 30)
        make_locations(self.tag, nights_at_home(3))
        learn_places(self.tag, now=self.now)
        SafePlace.objects.update(label="Home")

        learn_places(self.tag, now=self.now + datetime.timedelta(days=60))

        assert not SafePlace.objects.exists()

    def test_a_manual_place_is_left_alone(self):
        manual = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.MANUAL,
            latitude=HOME[0],
            longitude=HOME[1],
            radius=200,
        )
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        # Not duplicated by a learned place on top of it, and not changed
        assert list(SafePlace.objects.all()) == [manual]
        manual.refresh_from_db()
        assert manual.hours_spent == 0

    def test_an_active_place_found_again_stays_active(self):
        active = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=NEAR_HOME[0],
            longitude=NEAR_HOME[1],
            radius=100,
            active=True,
        )
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        # It moved onto what was found, rather than an inactive place
        # appearing next to it
        place = SafePlace.objects.get()
        assert place.pk == active.pk
        assert place.active
        assert (place.latitude, place.longitude) == pytest.approx(HOME)

    def test_an_active_place_wins_over_a_nearer_inactive_one(self):
        active = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0] - 0.0012,  # about 130 m south
            longitude=HOME[1],
            radius=100,
            active=True,
        )
        baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0] + 0.0009,  # about 100 m north
            longitude=HOME[1],
            radius=100,
        )
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        # The active one was moved onto what was found, and the inactive one,
        # though nearer, was dropped
        place = SafePlace.objects.get()
        assert place.pk == active.pk
        assert place.active
        assert (place.latitude, place.longitude) == pytest.approx(HOME)

    def test_the_nearest_overlapping_place_is_the_one_updated(self):
        far = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0] - 0.0015,  # about 170 m south
            longitude=HOME[1],
            radius=100,
        )
        near = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0] + 0.0004,  # about 45 m north
            longitude=HOME[1],
            radius=100,
        )
        make_locations(self.tag, nights_at_home(5))

        learn_places(self.tag, now=self.now)

        assert list(SafePlace.objects.values_list("pk", flat=True)) == [near.pk]
        assert not SafePlace.objects.filter(pk=far.pk).exists()

    def test_a_place_moving_where_another_one_was_is_saved(self):
        # a has to move onto where b still sits, so it is refused until b has
        # moved on as well
        a = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0],
            longitude=HOME[1],
            radius=100,
        )
        b = baker.make(
            SafePlace,
            tag=self.tag,
            source=SafePlace.Source.LEARNED,
            latitude=HOME[0] + 0.0019,  # about 210 m north
            longitude=HOME[1],
            radius=100,
        )
        a_moves_to = (HOME[0] + 0.0009, HOME[1])  # 100 m from a, 110 m from b
        b_moves_to = (HOME[0] + 0.0029, HOME[1])  # 110 m beyond b
        points = []
        for night in range(5):
            start = START + datetime.timedelta(days=night)
            # The longer stays, so a is the one saved first
            points += at(a_moves_to, start, hours=10)
            points += at(b_moves_to, start + datetime.timedelta(hours=11), hours=2)
        make_locations(self.tag, points)

        learn_places(self.tag, now=self.now)

        a.refresh_from_db()
        b.refresh_from_db()
        assert SafePlace.objects.count() == 2
        assert (a.latitude, a.longitude) == pytest.approx(a_moves_to)
        assert (b.latitude, b.longitude) == pytest.approx(b_moves_to)
