"""
Learns the places a tag usually sits at, from its location history.

Points are first collapsed into stays (the tag sitting in one spot for a while)
and each stay is weighted by how long it lasted, not by how many reports it
produced. Otherwise a road travelled every day, which can produce plenty of
reports, would look as important as home.
"""

import datetime
import logging
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from locations.models import TagLocation
from safe_places.models import SafePlace
from safe_places.utils import distance_meters

logger = logging.getLogger(__name__)

# How much history places are learned from
LOOKBACK_DAYS = 30
# Reports this close to each other are the tag sitting still
STAY_RADIUS_METERS = 75
# Shorter visits never make a place or add to its time, only to its days
MIN_STAY_MINUTES = 15
# Longest silence between two reports that still counts as time spent there
MAX_GAP_HOURS = 3
# Visits this close to each other are the same place
CLUSTER_RADIUS_METERS = 150
# Find My is only accurate to tens of metres, so no place is smaller
MIN_RADIUS_METERS = 100
MAX_RADIUS_METERS = 300
# A place has to earn it: this much time, spread over this many days
MIN_HOURS = 1
MIN_DAYS = 3


@dataclass
class Stay:
    latitude: float
    longitude: float
    start: datetime.datetime
    end: datetime.datetime
    duration: datetime.timedelta = datetime.timedelta()
    reports: list = field(default_factory=list)

    def __post_init__(self):
        self.reports.append(self.start)

    def add(self, latitude, longitude, timestamp, max_gap):
        # Running mean, so the centre settles on where the tag actually is
        # rather than wherever the first report happened to land
        self.reports.append(timestamp)
        self.latitude += (latitude - self.latitude) / len(self.reports)
        self.longitude += (longitude - self.longitude) / len(self.reports)
        # Reports can be hours apart while the tag never moved. Count the gap,
        # but only up to a point: a long silence is not proof it stayed.
        self.duration += min(timestamp - self.end, max_gap)
        self.end = timestamp

    @property
    def days(self):
        """
        Local calendar days the tag was actually reported here. Not every day
        between start and end: a week-long silence is no evidence for the days
        in between.
        """
        return {timezone.localtime(timestamp).date() for timestamp in self.reports}


@dataclass
class Cluster:
    latitude: float
    longitude: float
    stays: list = field(default_factory=list)
    # Visits too short to count as time spent, but still proof the tag was
    # here that day. Find My often catches only a report or two of a visit.
    brief_stays: list = field(default_factory=list)
    duration: datetime.timedelta = datetime.timedelta()

    def add(self, stay):
        # Centre weighted by time spent, so a long night at home pulls it more
        # than a short stop at the gate
        total = (self.duration + stay.duration).total_seconds()
        weight = stay.duration.total_seconds() / total if total else 1
        self.latitude += (stay.latitude - self.latitude) * weight
        self.longitude += (stay.longitude - self.longitude) * weight
        self.duration += stay.duration
        self.stays.append(stay)

    @property
    def days(self):
        return set().union(*(stay.days for stay in self.stays + self.brief_stays))

    @property
    def first_seen(self):
        return min(stay.start for stay in self.stays + self.brief_stays)

    @property
    def last_seen(self):
        return max(stay.end for stay in self.stays + self.brief_stays)

    @property
    def radius(self):
        spread = max(
            distance_meters(self.latitude, self.longitude, s.latitude, s.longitude)
            for s in self.stays
        )
        # Find My is only accurate to tens of metres, so a place is never
        # smaller than the minimum, however tight its stays are
        return round(
            min(
                max(
                    spread + STAY_RADIUS_METERS,
                    MIN_RADIUS_METERS,
                ),
                MAX_RADIUS_METERS,
            )
        )


def find_stays(points):
    """
    Split (latitude, longitude, timestamp) points, oldest first, into stays,
    however short.
    """
    max_gap = datetime.timedelta(hours=MAX_GAP_HOURS)

    stays = []
    current = None
    for latitude, longitude, timestamp in points:
        if current and (
            distance_meters(current.latitude, current.longitude, latitude, longitude)
            <= STAY_RADIUS_METERS
        ):
            current.add(latitude, longitude, timestamp, max_gap)
            continue
        if current:
            stays.append(current)
        current = Stay(latitude, longitude, start=timestamp, end=timestamp)
    if current:
        stays.append(current)

    return stays


def cluster_stays(stays):
    """
    Group stays at the same spot into clusters. Longest stays go first so they
    set the centres, rather than whichever brief stop came first in time.
    """
    clusters = []
    for stay in sorted(stays, key=lambda s: s.duration, reverse=True):
        nearest = min(
            clusters,
            key=lambda c: distance_meters(
                c.latitude, c.longitude, stay.latitude, stay.longitude
            ),
            default=None,
        )
        if nearest and (
            distance_meters(
                nearest.latitude, nearest.longitude, stay.latitude, stay.longitude
            )
            <= CLUSTER_RADIUS_METERS
        ):
            nearest.add(stay)
        else:
            cluster = Cluster(stay.latitude, stay.longitude)
            cluster.add(stay)
            clusters.append(cluster)
    return clusters


def find_places(points):
    """Clusters the tag returns to: enough time spent, over enough days."""
    min_stay = datetime.timedelta(minutes=MIN_STAY_MINUTES)
    min_duration = datetime.timedelta(hours=MIN_HOURS)

    stays = find_stays(points)
    # Only stays long enough to mean something make places, so passing by
    # never does
    clusters = cluster_stays([stay for stay in stays if stay.duration >= min_stay])
    # The rest only add days to the place they fall in
    for stay in stays:
        if stay.duration >= min_stay:
            continue
        for cluster in clusters:
            if (
                distance_meters(
                    cluster.latitude, cluster.longitude, stay.latitude, stay.longitude
                )
                <= cluster.radius
            ):
                cluster.brief_stays.append(stay)
                break

    return [
        cluster
        for cluster in clusters
        if cluster.duration >= min_duration and len(cluster.days) >= MIN_DAYS
    ]


def _plan(tag, clusters):
    """
    Turn the clusters found into the safe places to save: each one either
    moves the nearest stored learned place it overlaps, or is a new place.
    Nothing is saved yet. Returns those places and the stored learned places
    that were not found again.
    """
    stored = list(tag.safe_places.all())
    manual = [p for p in stored if p.source == SafePlace.Source.MANUAL]
    learned = [p for p in stored if p.source == SafePlace.Source.LEARNED]

    planned = []
    # Most time spent first, so when two clusters collide the stronger wins
    for cluster in sorted(clusters, key=lambda c: c.duration, reverse=True):
        found = SafePlace(
            tag=tag,
            source=SafePlace.Source.LEARNED,
            latitude=cluster.latitude,
            longitude=cluster.longitude,
            radius=cluster.radius,
            hours_spent=round(cluster.duration.total_seconds() / 3600, 1),
            days_seen=len(cluster.days),
            first_seen=cluster.first_seen,
            last_seen=cluster.last_seen,
        )
        # Already covered by a place someone drew by hand, or by a stronger
        # cluster found in this same run
        if any(found.overlaps(other) for other in manual + planned):
            continue

        candidates = [
            place for place in learned if place not in planned and found.overlaps(place)
        ]
        if not candidates:
            planned.append(found)
            continue
        # A place someone approved wins, so their decision stays with it
        approved = [place for place in candidates if place.active]
        place = min(approved or candidates, key=found.distance_to)
        for name in (
            "latitude",
            "longitude",
            "radius",
            "hours_spent",
            "days_seen",
            "first_seen",
            "last_seen",
        ):
            setattr(place, name, getattr(found, name))
        planned.append(place)

    gone = [place for place in learned if place not in planned]
    return planned, gone


@transaction.atomic
def learn_places(tag, now=None):
    """
    Relearn a tag's places from its recent history. New places start inactive,
    so none is safe until someone ticks it. Learned places no longer found are
    removed unless someone made them active, as that decision is worth
    keeping; one still inactive was only ever a suggestion. Manual places are
    never changed.
    """
    now = now or timezone.now()
    since = now - datetime.timedelta(days=LOOKBACK_DAYS)
    points = (
        TagLocation.objects.filter(tag=tag, timestamp__gte=since, timestamp__lte=now)
        .order_by("timestamp")
        .values_list("latitude", "longitude", "timestamp")
    )
    clusters = find_places(
        (float(latitude), float(longitude), timestamp)
        for latitude, longitude, timestamp in points.iterator()
    )
    planned, gone = _plan(tag, clusters)

    # Out of the way first, so they cannot block a place moving onto them
    for place in gone:
        if not place.active:
            place.delete()

    # A place moving onto where another one still sits is refused until that
    # one has moved too, so keep going round while anything gets saved
    pending = planned
    while pending:
        refused = []
        for place in pending:
            try:
                place.save()
            except ValidationError:
                refused.append(place)
        if len(refused) == len(pending):
            break
        pending = refused

    # Whatever is still refused overlaps something that is staying put
    for place in pending:
        logger.warning(f"Not saving {place}: it overlaps another safe place")
        if place.pk and not place.active:
            place.delete()

    return tag.safe_places.all()
