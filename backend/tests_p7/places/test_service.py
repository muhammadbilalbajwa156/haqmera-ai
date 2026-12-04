from urllib.parse import parse_qs, urlsplit

import pytest

from haqmera.core.interfaces import Principal
from haqmera.core.localization import Locale
from haqmera.places.maps import ApproximateLocation, MapsUnavailable, RouteEstimate
from haqmera.places.registry import Directory, load_directory
from haqmera.runtime.errors import Forbidden, NotFound, RateLimited
from haqmera.schemas.common import Language, Script
from haqmera.schemas.domain import EmploymentInfo, WorkerProfile
from haqmera.security.consent import Consent


def url_query(value):
    return parse_qs(urlsplit(value).query)


@pytest.mark.parametrize("district", ["Rahim Yar Khan", "رحیم یار خان", "RYK", "  rAhImYaR KhAn ", "RahimyarKhan"])
async def test_exact_district_aliases(district, make_places, worker, repo, maps):
    result = await make_places().lookup(repo, worker, Locale(), district=district, kind="labour")
    assert result.status == "found" and result.basis == "district"
    (row,) = result.offices
    assert row.id == "pb-labour-rahim-yar-khan"
    assert row.phone == "068-9230024"
    assert row.retrieved_on.isoformat() == "2026-12-01"
    assert row.distance_meters is None and row.travel_time_seconds is None
    assert url_query(row.directions_url)["api"] == ["1"]
    assert "Rahim Yar Khan" in url_query(row.directions_url)["destination"][0]
    maps.route_matrix.assert_not_awaited()
    maps.find_place_id.assert_not_awaited()


@pytest.mark.parametrize("district", ["Vehari", "Khushab", "Lahore extra", "Karachi"])
async def test_only_verified_punjab_helplines_when_no_office(district, make_places, worker, repo):
    result = await make_places().lookup(repo, worker, Locale(), district=district, kind="labour")
    assert result.status == "no_verified_offices" and not result.offices
    assert {item.number: item.source_url.host for item in result.emergency} == {
        "15": "www.punjabpolice.gov.pk",
        "1122": "www.rescue.gov.pk",
    }
    assert all(item.jurisdiction == "Punjab, Pakistan" for item in result.emergency)
    assert district not in result.message


@pytest.mark.parametrize(
    ("locale", "name", "suggestion"),
    [
        (Locale(), "محکمہ محنت", "نقشے پر"),
        (Locale(Language.URDU, Script.ROMAN), "Mehkama-e-Mehnat", "naqshe"),
        (Locale(Language.PUNJABI, Script.ROMAN), "محکمہ محنت تے", "نقشے تے"),
        (Locale(Language.ENGLISH), "Labour and HR", "open directions"),
    ],
)
async def test_localized_result(locale, name, suggestion, make_places, worker, repo):
    result = await make_places().lookup(repo, worker, locale, district="LAHORE")
    assert name in result.offices[0].name
    assert suggestion in result.message
    assert (result.language, result.script) == (locale.language, locale.script)
    assert result.offices[0].address
    assert not result.emergency


@pytest.mark.parametrize(
    ("province", "consent", "expected"),
    [
        ("Punjab", True, "found"),
        ("پنجاب", True, "found"),
        (None, True, "found"),
        ("Sindh", True, "needs_district"),
        ("Punjab", False, "needs_district"),
    ],
)
async def test_saved_district_requires_consent_and_correct_province(
    province, consent, expected, make_places, worker, repo, maps
):
    profile = WorkerProfile(
        user_id=worker.user_id,
        employment=EmploymentInfo(province=province, city="Rahim Yar Khan"),
        consents={Consent.EMPLOYMENT_DETAILS: consent},
    )
    await repo.upsert_profile(profile, expected_version=None)
    result = await make_places(text_search_enabled=True).lookup(repo, worker, Locale())
    assert result.status == expected
    maps.find_place_id.assert_not_awaited()


async def test_profile_reads_are_bound_to_authenticated_caller(make_places, worker, repo):
    await repo.upsert_profile(
        WorkerProfile(
            user_id="another-worker",
            employment=EmploymentInfo(province="Punjab", city="Lahore"),
            consents={Consent.EMPLOYMENT_DETAILS: True},
        ),
        expected_version=None,
    )
    assert (await make_places().lookup(repo, worker, Locale())).status == "needs_district"


async def test_cross_account_repository_record_is_rejected(make_places, worker, repo, monkeypatch):
    async def mismatched(_uid):
        return WorkerProfile(user_id="another-worker")

    monkeypatch.setattr(repo, "get_profile", mismatched)
    with pytest.raises(Forbidden):
        await make_places().lookup(repo, worker, Locale())


async def test_deleted_account_cannot_start_lookup(make_places, worker, repo, maps):
    await repo.start_account_deletion(worker.user_id)
    with pytest.raises(NotFound):
        await make_places(text_search_enabled=True).lookup(
            repo, worker, Locale(), district="Lahore", enrich_directions=True
        )
    maps.find_place_id.assert_not_awaited()


async def test_route_ranking_uses_matching_verified_addresses_and_does_not_save_location(
    make_places, worker, repo, maps
):
    origin = ApproximateLocation(31.5641234, 74.314567)
    maps.route_matrix.return_value = {
        "pb-labour-lahore-secretariat": RouteEstimate(3750, 910),
        "pb-labour-rahim-yar-khan": RouteEstimate(500000, 9500),
        "pb-ombudsperson-lahore": RouteEstimate(2500, 600),
        "pb-labour-khushab": RouteEstimate(125, 10),
    }
    service = make_places(routes_enabled=True)
    result = await service.lookup(repo, worker, Locale(Language.ENGLISH), location=origin)
    assert result.basis == "driving_distance"
    assert [x.id for x in result.offices] == ["pb-ombudsperson-lahore", "pb-labour-lahore-secretariat"]
    assert result.offices[0].travel_time_seconds == 600
    assert result.offices[0].distance_label == "About 2.5 km by car"
    assert result.maps_attribution == "Google Maps"
    assert "2.5" not in result.message
    assert origin == ApproximateLocation(31.56, 74.31)
    assert not service._place_ids
    assert all("origin" not in url_query(office.directions_url) for office in result.offices)
    assert len(maps.route_matrix.await_args.args[1]) == len(load_directory().verified(None, None))
    assert not await repo.get_profile(worker.user_id)


async def test_routes_do_not_cache_location_or_reuse_route_estimates(make_places, worker, repo, maps):
    maps.route_matrix.return_value = {"pb-labour-lahore-secretariat": RouteEstimate(1100, 212)}
    service = make_places(routes_enabled=True)
    for lat in (31.5609, 31.5621):
        await service.lookup(repo, worker, Locale(), location=ApproximateLocation(lat, 74.3123))
    assert maps.route_matrix.await_count == 2
    assert not service._place_ids


@pytest.mark.parametrize(
    "settings",
    [
        {},
        {"routes_enabled": True, "request_cost_limit_usd": "0.004"},
        {"routes_enabled": True, "max_route_destinations": 1},
    ],
)
async def test_budget_and_disabled_routes_fall_back_without_dispatch(settings, make_places, worker, repo, maps):
    result = await make_places(**settings).lookup(
        repo,
        worker,
        Locale(),
        district="Lahore",
        location=ApproximateLocation(31.56, 74.31),
    )
    assert result.basis == "district" and result.offices
    assert all(office.distance_meters is None for office in result.offices)
    maps.route_matrix.assert_not_awaited()


async def test_route_outage_falls_back_to_saved_district(make_places, worker, repo, maps):
    await repo.upsert_profile(
        WorkerProfile(
            user_id=worker.user_id,
            employment=EmploymentInfo(city="Multan"),
            consents={Consent.EMPLOYMENT_DETAILS: True},
        ),
        expected_version=None,
    )
    maps.route_matrix.side_effect = MapsUnavailable
    result = await make_places(routes_enabled=True).lookup(
        repo, worker, Locale(), location=ApproximateLocation(31.56, 74.31)
    )
    assert result.basis == "district"
    assert all(item.district == "ملتان" for item in result.offices)


async def test_places_cache_keeps_only_verified_match_place_id(make_places, worker, repo, maps):
    service = make_places(text_search_enabled=True)
    maps.find_place_id.return_value = "test_place_id"
    for actor in (worker, Principal("worker-two", "dev")):
        result = await service.lookup(repo, actor, Locale(), district="Lahore", enrich_directions=True)
        assert url_query(result.offices[0].directions_url)["destination_place_id"] == ["test_place_id"]
        assert all("destination_place_id" not in url_query(x.directions_url) for x in result.offices[1:])
    maps.find_place_id.assert_awaited_once()
    assert list(service._place_ids) == ["pb-labour-lahore-secretariat"]


async def test_failed_place_enrichment_preserves_public_address_link(make_places, worker, repo, maps):
    maps.find_place_id.side_effect = MapsUnavailable
    service = make_places(text_search_enabled=True)
    result = await service.lookup(repo, worker, Locale(), district="Lahore", enrich_directions=True)
    assert "destination_place_id" not in url_query(result.offices[0].directions_url)
    assert not service._place_ids


async def test_places_search_affordability_is_checked_before_dispatch(make_places, worker, repo, maps):
    result = await make_places(text_search_enabled=True, request_cost_limit_usd="0.031").lookup(
        repo, worker, Locale(), district="Lahore", enrich_directions=True
    )
    assert result.status == "found"
    maps.find_place_id.assert_not_awaited()


async def test_per_principal_rate_limit_applies_even_with_cache(make_places, worker, repo):
    service = make_places(rate_per_minute=1)
    await service.lookup(repo, worker, Locale(), district="Lahore")
    with pytest.raises(RateLimited):
        await service.lookup(repo, worker, Locale(), district="Lahore")
    assert (await service.lookup(repo, Principal("other", "dev"), Locale(), district="Lahore")).offices


def test_registry_requires_explicit_verification():
    data = load_directory().model_dump(mode="json")
    del data["offices"][0]["verification_status"]
    with pytest.raises(ValueError, match="verification_status"):
        Directory.model_validate(data)


async def test_simultaneous_district_lookups_share_a_verified_pin_fetch(make_places, worker, repo, maps):
    from asyncio import Event, create_task

    waiting = Event()
    release = Event()

    async def find_pin(_office):
        waiting.set()
        await release.wait()
        return "test-place-id"

    maps.find_place_id.side_effect = find_pin
    service = make_places(text_search_enabled=True)
    options = {"district": "Lahore", "enrich_directions": True}
    first = create_task(service.lookup(repo, worker, Locale(), **options))
    await waiting.wait()
    second = create_task(service.lookup(repo, Principal("other", "dev"), Locale(), **options))
    release.set()
    for result in (await first, await second):
        assert url_query(result.offices[0].directions_url)["destination_place_id"] == ["test-place-id"]
    maps.find_place_id.assert_awaited_once()


async def test_expired_pin_is_revalidated(make_places, worker, repo, maps, monkeypatch):
    from haqmera.places import service as service_module

    clock = [0]
    monkeypatch.setattr(service_module, "monotonic", lambda: clock[0])
    maps.find_place_id.side_effect = ["initial-pin", None]
    service = make_places(text_search_enabled=True, place_id_ttl_seconds=5)
    options = {"district": "Lahore", "enrich_directions": True}
    await service.lookup(repo, worker, Locale(), **options)
    clock[0] = 6
    result = await service.lookup(repo, worker, Locale(), **options)
    assert "destination_place_id" not in url_query(result.offices[0].directions_url)
    assert maps.find_place_id.await_count == 2
