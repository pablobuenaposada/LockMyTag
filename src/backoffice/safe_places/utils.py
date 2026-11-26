import math

EARTH_RADIUS_METERS = 6371000


def distance_meters(lat1, lon1, lat2, lon2):
    """
    Haversine distance. Accurate to well under a metre at these scales and much
    cheaper than geopy, which matters over tens of thousands of points.
    """
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_METERS * math.asin(math.sqrt(a))
