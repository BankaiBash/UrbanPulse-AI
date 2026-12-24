"""Verified public traffic dataset source registry for Module 3."""

from __future__ import annotations

from urbanpulse.common.provenance import DataType
from urbanpulse.traffic.models import TrafficDatasetSpec

TRAFFIC_DATASET_REGISTRY: dict[str, TrafficDatasetSpec] = {
    "metr_la": TrafficDatasetSpec(
        dataset_id="metr_la",
        display_name="METR-LA Highway Traffic Speed Benchmark",
        city_id="los_angeles",
        city_label="Los Angeles County, California, USA (Benchmark City — NOT Kolkata)",
        data_type=DataType.BENCHMARK_CITY,
        source_name="Caltrans PeMS / DCRNN (Li et al., ICLR 2018) via Zenodo Record 5146275 & GitHub",
        observations_url="https://zenodo.org/api/records/5146275/files/METR-LA.csv/content",
        sensors_url=(
            "https://raw.githubusercontent.com/liyaguang/DCRNN/master/data/sensor_graph/"
            "graph_sensor_locations.csv"
        ),
        license="CC BY 4.0 (Zenodo mirror 5146275; underlying Caltrans PeMS public data)",
        expected_md5_observations="d3adaa79856bf610f25558fc242c7190",
        expected_sensor_count=207,
        sampling_interval_minutes=5,
        speed_unit="mph",
        timezone="America/Los_Angeles",
        caveats=[
            "BENCHMARK_CITY: Los Angeles County highway loop detectors, NOT Kolkata traffic.",
            "Zero-speed readings (0.0 mph) frequently represent loop-detector dropouts in PeMS/METR-LA and are flagged rather than silently deleted.",
            "Timestamps in METR-LA.csv are naive local Los Angeles timestamps (March–June 2012) localized to America/Los_Angeles.",
        ],
    ),
    "pems_bay": TrafficDatasetSpec(
        dataset_id="pems_bay",
        display_name="PEMS-BAY Highway Traffic Speed Benchmark",
        city_id="san_francisco_bay",
        city_label="San Francisco Bay Area, California, USA (Benchmark City — NOT Kolkata)",
        data_type=DataType.BENCHMARK_CITY,
        source_name="Caltrans PeMS / DCRNN (Li et al., ICLR 2018) via Zenodo Record 5146275 & GitHub",
        observations_url="https://zenodo.org/api/records/5146275/files/PEMS-BAY.csv/content",
        sensors_url=(
            "https://raw.githubusercontent.com/liyaguang/DCRNN/master/data/sensor_graph/"
            "graph_sensor_locations_bay.csv"
        ),
        license="CC BY 4.0 (Zenodo mirror 5146275; underlying Caltrans PeMS public data)",
        expected_md5_observations="c8dea58987a5882e946217c22fdb8256",
        expected_sensor_count=325,
        sampling_interval_minutes=5,
        speed_unit="mph",
        timezone="America/Los_Angeles",
        caveats=[
            "BENCHMARK_CITY: San Francisco Bay Area highway loop detectors, NOT Kolkata traffic.",
            "Secondary benchmark registered for fallback/extensibility; METR-LA is the primary Module 3 target.",
        ],
    ),
}


def get_traffic_dataset_spec(dataset_id: str) -> TrafficDatasetSpec:
    """Return validated TrafficDatasetSpec or raise KeyError."""
    if dataset_id not in TRAFFIC_DATASET_REGISTRY:
        available = ", ".join(sorted(TRAFFIC_DATASET_REGISTRY))
        raise KeyError(f"Unknown traffic dataset '{dataset_id}'. Available: {available}")
    return TRAFFIC_DATASET_REGISTRY[dataset_id]


def list_traffic_datasets() -> list[TrafficDatasetSpec]:
    """Return all registered traffic benchmark datasets."""
    return [TRAFFIC_DATASET_REGISTRY[k] for k in sorted(TRAFFIC_DATASET_REGISTRY)]
