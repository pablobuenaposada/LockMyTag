from geopy.distance import distance

from safe_places.models import SafePlace


def is_within_radius(lat1, lon1, lat2, lon2, radius_meters):
    """
    Returns True if (lat2, lon2) is within radius_meters of (lat1, lon1).
    """
    return distance((lat1, lon1), (lat2, lon2)).meters <= radius_meters


def where_safe(lock, latitude, longitude):
    """
    Where a tag at this point is fine under the lock: inside the lock's area,
    or inside one of the tag's active safe places. None when it is out of
    bounds. A lock without an area relies on the safe places alone.
    """
    latitude, longitude = float(latitude), float(longitude)
    # The area is all three fields or none, so the radius tells which
    if lock.radius is not None and is_within_radius(
        lock.latitude, lock.longitude, latitude, longitude, lock.radius
    ):
        return "inside the lock area"
    for place in SafePlace.objects.filter(tag_id=lock.tag_id, active=True):
        if place.contains(latitude, longitude):
            return f"in safe place {place.label}" if place.label else "in a safe place"
    return None
