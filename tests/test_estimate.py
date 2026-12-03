from datetime import date

import pytest

from app.estimate.engine import (
    Confidence,
    DateRange,
    EstimateError,
    EstimateInput,
    Leg,
    Milestones,
    estimate,
    load_config,
    parse_config,
)

SUV = "polestar-4-suv"

# A small fixed config so the expected dates below do not change when legs.toml is tuned.
# After Zeebrugge, the first port adds up to typically 5 days for SE and 7 days for NO.
PORTS = {
    "gothenburg": {
        "name": "Gothenburg",
        "short_sea": [2, 3, 5],
        "port": [0, 1, 3],
        "truck": {"SE": [1, 1, 2], "NO": [1, 2, 4]},
    },
    "wallhamn": {
        "name": "Wallhamn (Tjörn)",
        "short_sea": [2, 4, 8],
        "port": [1, 2, 4],
        "truck": {"SE": [1, 1, 3]},
    },
    "drammen": {
        "name": "Drammen",
        "short_sea": [2, 4, 8],
        "port": [1, 2, 5],
        "truck": {"NO": [1, 1, 4]},
    },
}


def make_config(countries=None, ports=None):
    return parse_config(
        {
            "sea_route": "cape",
            "dealer_work_days": 5,
            "legs": {
                "order_to_loaded": [30, 60, 90],
                "production_to_loaded": [10, 20, 30],
                "loaded_to_departure": [0, 2, 4],
                "sea_cape": [45, 50, 60],
                "sea_suez": [35, 40, 45],
                "zeebrugge_processing": [3, 7, 14],
                "registration_to_handover_point": [0, 4, 10],
            },
            "ports": ports or PORTS,
            "countries": countries or {"SE": ["gothenburg", "wallhamn"], "NO": ["drammen"]},
            "models": {
                SUV: {"name": "Polestar 4 SUV", "korea_only": True},
                "polestar-4": {"name": "Polestar 4", "korea_only": False},
            },
        }
    )


TEST_CONFIG = make_config()


def run(country="SE", model=SUV, **milestones):
    return estimate(EstimateInput(model, country, Milestones(**milestones)), TEST_CONFIG)


def test_only_order_date_known_gives_full_chain_with_low_confidence():
    result = run(order=date(2026, 9, 1))
    assert result.based_on == "order"
    assert result.confidence is Confidence.LOW
    assert [leg.leg for leg in result.legs] == [
        Leg.BEFORE_SHIP,
        Leg.LOADING,
        Leg.SEA,
        Leg.ZEEBRUGGE,
        Leg.SHORT_SEA,
        Leg.NORDIC_PORT,
        Leg.TRUCK,
        Leg.DEALER,
    ]
    # Likely: 1 Sep + 60 + 2 + 50 + 7 + (3 + 1 + 1) = Sun 3 Jan 2027 at the handover point, then 5
    # Swedish work days (6 Jan is a holiday) -> Mon 11 Jan 2027.
    assert result.legs[-1].start.likely == date(2027, 1, 3)
    assert result.pickup.likely == date(2027, 1, 11)
    assert result.pickup.earliest < result.pickup.likely < result.pickup.latest


def test_loaded_on_ship_known_starts_at_the_ship():
    result = run(order=date(2026, 9, 1), loaded_on_ship=date(2026, 11, 2))
    assert result.based_on == "loaded_on_ship"
    assert result.confidence is Confidence.MEDIUM
    assert result.legs[0].leg is Leg.LOADING
    assert result.legs[0].start == DateRange.exact(date(2026, 11, 2))
    # 2 Nov + 2 + 50 + 7 + 5 = 5 Jan 2027 (Tue); 6 Jan is a Swedish holiday -> Wed 13 Jan.
    assert result.legs[-1].start.likely == date(2027, 1, 5)
    assert result.pickup.likely == date(2027, 1, 13)


def test_norway_uses_its_own_ports_and_holidays():
    result = run(country="NO", loaded_on_ship=date(2026, 11, 2))
    # 2 Nov + 2 + 50 + 7 + 7 = 7 Jan 2027 (Thu) -> 5 Norwegian work days -> Thu 14 Jan.
    assert result.legs[-1].start.likely == date(2027, 1, 7)
    assert result.pickup.likely == date(2027, 1, 14)


def test_legs_after_zeebrugge_follow_each_other():
    result = run(loaded_on_ship=date(2026, 11, 2))
    legs = {leg.leg: leg for leg in result.legs}
    assert legs[Leg.SHORT_SEA].start == legs[Leg.ZEEBRUGGE].end
    assert legs[Leg.NORDIC_PORT].start == legs[Leg.SHORT_SEA].end
    assert legs[Leg.TRUCK].start == legs[Leg.NORDIC_PORT].end
    assert legs[Leg.DEALER].start == legs[Leg.TRUCK].end


def test_typical_comes_from_the_first_port_and_the_range_covers_all_ports():
    after = TEST_CONFIG.after_zeebrugge("SE")
    # Gothenburg is first: its typical values; min/max over Gothenburg and Wallhamn.
    assert after[Leg.SHORT_SEA] == (2, 3, 8)
    assert after[Leg.NORDIC_PORT] == (0, 1, 4)
    assert after[Leg.TRUCK] == (1, 1, 3)


def test_wallhamn_widens_the_range_but_keeps_the_likely_date():
    only_gothenburg = make_config(countries={"SE": ["gothenburg"], "NO": ["drammen"]})
    milestones = Milestones(loaded_on_ship=date(2026, 11, 2))
    narrow = estimate(EstimateInput(SUV, "SE", milestones), only_gothenburg)
    wide = estimate(EstimateInput(SUV, "SE", milestones), TEST_CONFIG)
    assert wide.pickup.likely == narrow.pickup.likely
    assert wide.pickup.latest > narrow.pickup.latest


def test_registration_known_tightens_the_estimate():
    without = run(loaded_on_ship=date(2026, 11, 2))
    result = run(loaded_on_ship=date(2026, 11, 2), registration=date(2026, 12, 28))
    assert result.based_on == "registration"
    assert result.confidence is Confidence.HIGH
    assert [leg.leg for leg in result.legs] == [Leg.INLAND, Leg.DEALER]
    spread = result.pickup.latest - result.pickup.earliest
    assert spread < without.pickup.latest - without.pickup.earliest


def test_holiday_in_the_dealer_week_pushes_pickup():
    # Registration Thu 17 Dec 2026, +4 days -> Mon 21 Dec at the handover point. The 5 work
    # days are 22, 23, 28, 29, 30 Dec (24 and 25 Dec are off) -> Wed 30 Dec, not Mon 28 Dec.
    result = run(registration=date(2026, 12, 17))
    assert result.legs[-1].start.likely == date(2026, 12, 21)
    assert result.pickup.likely == date(2026, 12, 30)


def test_handover_appointment_is_the_pickup_date():
    result = run(registration=date(2026, 12, 1), handover_appointment=date(2026, 12, 10))
    assert result.pickup == DateRange.exact(date(2026, 12, 10))
    assert result.confidence is Confidence.HIGH


def test_model_that_may_come_from_china_is_flagged():
    result = run(model="polestar-4", loaded_on_ship=date(2026, 11, 2))
    assert "model_may_be_built_in_china" in result.notes
    assert result.confidence is Confidence.LOW


def test_no_dates_is_an_error():
    with pytest.raises(EstimateError, match="At least one"):
        run()


def test_dates_out_of_order_are_an_error():
    with pytest.raises(EstimateError, match="before"):
        run(order=date(2026, 10, 1), loaded_on_ship=date(2026, 9, 1))


def test_unknown_model_and_country_are_errors():
    with pytest.raises(EstimateError, match="model"):
        run(model="polestar-2", order=date(2026, 9, 1))
    with pytest.raises(EstimateError, match="country"):
        run(country="DK", order=date(2026, 9, 1))


def test_invalid_leg_config_is_rejected():
    with pytest.raises(ValueError):
        parse_config(
            {
                "sea_route": "cape",
                "dealer_work_days": 5,
                "legs": {"sea_cape": [60, 50, 40]},
                "ports": {},
                "countries": {},
                "models": {},
            }
        )


def test_country_with_unknown_port_is_rejected():
    with pytest.raises(ValueError, match="unknown port"):
        make_config(countries={"SE": ["malmo"], "NO": ["drammen"]})


def test_port_without_truck_time_for_the_country_is_rejected():
    with pytest.raises(ValueError, match="no time for NO"):
        make_config(countries={"SE": ["gothenburg"], "NO": ["wallhamn"]})


def test_shipped_config_file_loads_and_estimates():
    config = load_config()
    assert config.dealer_work_days == 5
    result = estimate(EstimateInput(SUV, "SE", Milestones(loaded_on_ship=date(2026, 11, 2))))
    assert result.pickup.earliest <= result.pickup.likely <= result.pickup.latest
    assert set(config.countries) == {"SE", "NO"}
    assert config.countries["SE"] == ["gothenburg", "wallhamn"]
    assert config.ports["wallhamn"].name == "Wallhamn (Tjörn)"


# Truck time per region (#55).
REGION_PORTS = PORTS | {
    "drammen": PORTS["drammen"]
    | {"truck_regions": {"NO": {"South": [1, 1, 3], "North": [2, 4, 8]}}},
}


def test_truck_time_comes_from_the_region():
    config = make_config(ports=REGION_PORTS)
    assert config.regions("NO") == ["South", "North"]
    assert config.after_zeebrugge("NO", "North")[Leg.TRUCK] == (2, 4, 8)
    assert config.after_zeebrugge("NO", "South")[Leg.TRUCK] == (1, 1, 3)
    # Without a region the country's own truck time is used.
    assert config.after_zeebrugge("NO")[Leg.TRUCK] == (1, 1, 4)


def test_far_region_gives_a_later_pickup():
    config = make_config(ports=REGION_PORTS)
    loaded = Milestones(loaded_on_ship=date(2026, 11, 2))
    south = estimate(EstimateInput(SUV, "NO", loaded, region="South"), config)
    north = estimate(EstimateInput(SUV, "NO", loaded, region="North"), config)
    assert north.pickup.likely > south.pickup.likely
    assert north.pickup.latest > south.pickup.latest


def test_unknown_region_is_rejected():
    config = make_config(ports=REGION_PORTS)
    loaded = Milestones(loaded_on_ship=date(2026, 11, 2))
    with pytest.raises(EstimateError, match="Unknown region"):
        estimate(EstimateInput(SUV, "NO", loaded, region="Atlantis"), config)


def test_ports_of_a_country_need_the_same_regions():
    with pytest.raises(ValueError, match="same truck regions"):
        make_config(
            countries={"SE": ["gothenburg"], "NO": ["drammen", "gothenburg"]},
            ports=REGION_PORTS,
        )


def test_shipped_config_gives_tromso_a_later_pickup_than_oslo():
    from app.order_form import region_of

    loaded = Milestones(loaded_on_ship=date(2026, 11, 2))
    oslo = estimate(EstimateInput(SUV, "NO", loaded, "Oslo", region_of("Oslo")))
    tromso = estimate(EstimateInput(SUV, "NO", loaded, "Tromsø", region_of("Tromsø")))
    assert tromso.pickup.likely > oslo.pickup.likely
    assert tromso.pickup.latest > oslo.pickup.latest
