from __future__ import annotations

from dataclasses import dataclass, field

from .food_schedule import ScheduleWindow


@dataclass(frozen=True)
class FoodResource:
    resource_id: str
    agency_name: str
    site_name: str
    service_name: str
    service_track: str
    food_service_types: tuple[str, ...]
    eligibility_tags: tuple[str, ...]
    eligibility_logic: dict
    service_area: tuple[str, ...]
    city: str
    state: str
    zipcode: str
    address_1: str
    phone: str
    website: str
    email: str
    schedule_status: str
    schedule_windows: tuple[ScheduleWindow, ...]
    intake_methods: tuple[str, ...]
    document_requirements: tuple[str, ...]
    eligibility_text: str
    access_text: str


@dataclass(frozen=True)
class SearchRequest:
    counties: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    zipcodes: tuple[str, ...] = ()
    food_service_types: tuple[str, ...] = ()
    eligibility_tags: tuple[str, ...] = ()
    intake_methods: tuple[str, ...] = ()
    available_documents: tuple[str, ...] = ()
    service_tracks: tuple[str, ...] = ()
    schedule: dict = field(default_factory=dict)
    include_appointment_only: bool = True
    limit: int = 10


@dataclass(frozen=True)
class SearchResult:
    resource: FoodResource
    score: float
    matched_filters: tuple[str, ...] = field(default_factory=tuple)


class FoodResourceIndex:
    def __init__(self, resources: list[FoodResource]):
        self.resources = resources
        self.by_id = {resource.resource_id: resource for resource in resources}
        self.counties = sorted({county for r in resources for county in r.service_area})
        self.cities = sorted({r.city for r in resources if r.city})
        self.food_service_types = sorted({tag for r in resources for tag in r.food_service_types})
        self.eligibility_tags = sorted({tag for r in resources for tag in r.eligibility_tags})
        self.intake_methods = sorted({tag for r in resources for tag in r.intake_methods})
        self.document_requirements = sorted({tag for r in resources for tag in r.document_requirements})
        self.service_tracks = sorted({r.service_track for r in resources})
