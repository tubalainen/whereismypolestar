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
TEST_CONFIG = parse_config(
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
            "inland": {"SE": [3, 5, 10], "NO": [4, 7, 14]},
        },
        "models": {
            SUV: {"name": "Polestar 4 SUV", "korea_only": True},
            "polestar-4": {"name": "Polestar 4", "korea_only": False},
        },
    }
)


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
        Leg.INLAND,
        Leg.DEALER,
    ]
    # Likely: 1 Sep + 60 + 2 + 50 + 7 + 5 = Sun 3 Jan 2027 at the handover point, then 5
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


def test_norway_uses_its_own_inland_leg_and_holidays():
    result = run(country="NO", loaded_on_ship=date(2026, 11, 2))
    # 2 Nov + 2 + 50 + 7 + 7 = 7 Jan 2027 (Thu) -> 5 Norwegian work days -> Thu 14 Jan.
    assert result.legs[-1].start.likely == date(2027, 1, 7)
    assert result.pickup.likely == date(2027, 1, 14)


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
                "legs": {"sea_cape": [60, 50, 40], "inland": {}},
                "models": {},
            }
        )


def test_shipped_config_file_loads_and_estimates():
    config = load_config()
    assert config.dealer_work_days == 5
    result = estimate(EstimateInput(SUV, "SE", Milestones(loaded_on_ship=date(2026, 11, 2))))
    assert result.pickup.earliest <= result.pickup.likely <= result.pickup.latest
    assert set(config.inland) == {"SE", "NO"}
