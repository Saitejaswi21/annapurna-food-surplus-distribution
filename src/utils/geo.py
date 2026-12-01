"""Vectorized Haversine distance and urban travel-time matrix builders."""

from __future__ import annotations

from typing import Sequence

import numpy as np
from numpy.typing import NDArray

EARTH_RADIUS_KM = 6371.0088


def haversine_distance_matrix(
    origins: Sequence[tuple[float, float]],
    destinations: Sequence[tuple[float, float]] | None = None,
) -> NDArray[np.float64]:
    """Compute pairwise Haversine distances (km) between origins and destinations.

    Args:
        origins: Sequence of ``(latitude, longitude)`` pairs in decimal degrees.
        destinations: Optional sequence of ``(latitude, longitude)`` pairs. If omitted,
            computes the square symmetric matrix among ``origins``.

    Returns:
        2D NumPy float64 array of shape ``(len(origins), len(destinations))``.
    """
    if len(origins) == 0:
        dest_len = 0 if destinations is None else len(destinations)
        return np.zeros((0, dest_len), dtype=np.float64)

    if destinations is None:
        destinations = origins
    elif len(destinations) == 0:
        return np.zeros((len(origins), 0), dtype=np.float64)

    orig_rad = np.radians(np.asarray(origins, dtype=np.float64))
    dest_rad = np.radians(np.asarray(destinations, dtype=np.float64))

    lat1 = orig_rad[:, 0:1]
    lon1 = orig_rad[:, 1:2]
    lat2 = dest_rad[:, 0:1].T
    lon2 = dest_rad[:, 1:2].T

    dlat = lat2 - lat1
    dlon = lon2 - lon1

    a = np.sin(dlat / 2.0) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2.0) ** 2
    c = 2.0 * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))
    return EARTH_RADIUS_KM * c


def travel_time_matrix(
    distance_km_matrix: NDArray[np.float64],
    urban_speed_kmh: float = 22.0,
    loading_buffer_min: float = 10.0,
    zero_diagonal: bool = False,
) -> NDArray[np.float64]:
    """Convert a distance matrix (km) to a travel-time matrix (minutes).

    Args:
        distance_km_matrix: 2D array of distances in km.
        urban_speed_kmh: Average urban road speed in km/h (default 22 km/h).
        loading_buffer_min: Fixed loading/unloading buffer added per leg in minutes.
        zero_diagonal: If True and matrix is square, sets diagonal entries to 0.0.

    Returns:
        2D NumPy float64 array of travel times in minutes.
    """
    if urban_speed_kmh <= 0:
        raise ValueError("urban_speed_kmh must be positive.")
    if loading_buffer_min < 0:
        raise ValueError("loading_buffer_min cannot be negative.")

    if distance_km_matrix.size == 0:
        return np.zeros_like(distance_km_matrix, dtype=np.float64)

    time_min = (distance_km_matrix / urban_speed_kmh) * 60.0 + loading_buffer_min
    if zero_diagonal and time_min.shape[0] == time_min.shape[1]:
        np.fill_diagonal(time_min, 0.0)
    return time_min


def build_distance_and_time_matrices(
    origins: Sequence[tuple[float, float]],
    destinations: Sequence[tuple[float, float]] | None = None,
    urban_speed_kmh: float = 22.0,
    loading_buffer_min: float = 10.0,
    zero_diagonal: bool = False,
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    """Build paired Haversine distance (km) and travel-time (minutes) matrices."""
    dist_km = haversine_distance_matrix(origins, destinations)
    time_min = travel_time_matrix(
        dist_km,
        urban_speed_kmh=urban_speed_kmh,
        loading_buffer_min=loading_buffer_min,
        zero_diagonal=zero_diagonal,
    )
    return dist_km, time_min
