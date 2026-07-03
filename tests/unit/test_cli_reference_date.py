from datetime import date

from retail_agent.bootstrap.settings import ASSIGNMENT_REFERENCE_DATE
from retail_agent.cli.app import resolve_store_today


def test_resolve_store_today_defaults_to_assignment_date():
    assert resolve_store_today(use_real_today=False) == ASSIGNMENT_REFERENCE_DATE


def test_resolve_store_today_can_use_real_calendar_date():
    assert resolve_store_today(use_real_today=True) == date.today()
