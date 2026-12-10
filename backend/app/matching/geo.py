"""Distance between a family's zip and a provider. Zip centres are a small fixed table, not a geocoder."""
from math import asin, cos, radians, sin, sqrt

# zip -> (lat, lng) of roughly the middle of the zip
ZIP_CENTRES = {
    "98115": (47.685, -122.297),
    "98105": (47.661, -122.290),
    "98103": (47.672, -122.342),
    "98122": (47.609, -122.297),
    "98109": (47.632, -122.345),
    "98133": (47.740, -122.343),
    "98033": (47.677, -122.193),
    "98004": (47.616, -122.205),
    "98052": (47.680, -122.121),
    "98055": (47.447, -122.202),
    "98201": (47.988, -122.200),
    "98402": (47.254, -122.441),
}


def miles_between(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Straight-line miles (haversine). Good enough to rank; not a drive time."""
    lat1, lng1, lat2, lng2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lng2 - lng1) / 2) ** 2
    return 3958.8 * 2 * asin(sqrt(h))
