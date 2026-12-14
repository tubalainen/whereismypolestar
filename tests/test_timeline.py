from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.estimate.engine import EstimateInput, Milestones, estimate
from app.main import app, nice_date, today
from app.timeline import StepState, build_timeline

SUV = "polestar-4-suv"


def make(country="SE", **milestones):
    return estimate(EstimateInput(SUV, country, Milestones(**milestones)))


def states(timeline):
    return {step.key: step.state for step in timeline.steps}


def test_car_at_sea_marks_sea_as_current():
    est = make(loaded_on_ship=date(2026, 11, 2))
    timeline = build_timeline(est, "SE", date(2026, 11, 30))
    assert states(timeline) == {
        "loading": StepState.DONE,
        "sea": StepState.CURRENT,
        "zeebrugge": StepState.UPCOMING,
        "short_sea": StepState.UPCOMING,
        "nordic_port": StepState.UPCOMING,
        "truck": StepState.UPCOMING,
        "dealer": StepState.UPCOMING,
    }
    assert timeline.current_title == "At sea to Zeebrugge"
    assert timeline.days_to_pickup == (est.pickup.likely - date(2026, 11, 30)).days
    assert timeline.pickup_earliest <= timeline.pickup_likely <= timeline.pickup_latest


def test_exactly_one_step_is_current_while_on_the_way():
    est = make(loaded_on_ship=date(2026, 10, 1))
    for offset in range(0, 90, 3):
        day = date.fromordinal(date(2026, 10, 1).toordinal() + offset)
        current = [s for s in build_timeline(est, "SE", day).steps if s.state is StepState.CURRENT]
        if day < est.pickup.likely:
            assert len(current) == 1, day


def test_after_likely_pickup_everything_is_done():
    est = make(loaded_on_ship=date(2026, 1, 5))
    timeline = build_timeline(est, "SE", date(2026, 11, 30))
    assert all(step.state is StepState.DONE for step in timeline.steps)
    assert timeline.current_title == "Ready for pickup, or very close"
    assert timeline.days_to_pickup == 0


def test_dealer_step_shows_the_work_days_and_country_texts():
    est = make(country="NO", loaded_on_ship=date(2026, 11, 2))
    timeline = build_timeline(est, "NO", date(2026, 11, 30))
    titles = [step.title for step in timeline.steps]
    assert "Detailing and pickup scheduling (5 work days)" in titles
    assert "By ship to Norway" in titles
    assert any("Norway" in line for line in timeline.assumptions)


def test_swedish_steps_and_assumptions_name_gothenburg_and_wallhamn():
    est = make(loaded_on_ship=date(2026, 11, 2))
    timeline = build_timeline(est, "SE", date(2026, 11, 30))
    by_key = {step.key: step for step in timeline.steps}
    assert by_key["short_sea"].description.endswith("to Gothenburg or Wallhamn (Tjörn).")
    assert by_key["truck"].title == "By truck to the handover point"
    port_line = next(line for line in timeline.assumptions if "arrive in" in line)
    assert "Gothenburg, or in Wallhamn (Tjörn)" in port_line
    assert "In port: typically" in port_line


def test_registration_based_timeline_has_the_last_stretch_only():
    est = make(registration=date(2026, 11, 27))
    timeline = build_timeline(est, "SE", date(2026, 11, 30))
    assert [s.key for s in timeline.steps] == ["inland", "dealer"]
    assert timeline.steps[0].title == "On the way to the handover point in Sweden"
    assert timeline.based_on == "the date your car got its registration number"


def test_appointment_only_has_no_steps():
    est = make(handover_appointment=date(2026, 12, 10))
    timeline = build_timeline(est, "SE", date(2026, 11, 30))
    assert timeline.steps == []
    assert timeline.days_to_pickup == 10
    assert timeline.current_title == "Pickup booked"


def test_nice_date():
    assert nice_date(date(2027, 1, 15)) == "Fri 15 Jan 2027"


@pytest.fixture
def client():
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_result_page_renders_timeline_current_stage_and_explanation(client):
    page = client.post(
        "/estimate", data={"model": SUV, "city": "Malmö", "loaded_on_ship": "2026-11-02"}
    )
    assert page.status_code == 200
    html = page.text
    assert 'id="result"' in html
    assert 'class="step current" data-leg="sea" aria-current="step"' in html
    assert 'class="step done" data-leg="loading"' in html
    assert 'data-leg="pickup"' in html
    assert "Most likely between" in html
    assert "Detailing and pickup scheduling (5 work days)" in html
    assert "How is this calculated?" in html
    assert "docs/shipping-research.md" in html
    assert "the date your car was loaded on the ship" in html


def test_result_page_for_appointment_only(client):
    page = client.post(
        "/estimate", data={"model": SUV, "city": "Oslo", "handover_appointment": "2026-12-10"}
    )
    assert page.status_code == 200
    assert "Thu 10 Dec 2026" in page.text
    assert "This is the date of your pickup appointment." in page.text


def test_china_note_for_polestar_4(client):
    page = client.post(
        "/estimate", data={"model": "polestar-4", "city": "Oslo", "loaded_on_ship": "2026-11-02"}
    )
    assert "Some Polestar 4 Cupé cars are built in China." in page.text
