"""Названия стран по коду номера."""

from nodus import numberplan
from nodus.countries import NAMES, country_of


def test_every_known_country_code_has_a_name():
    assert set(NAMES) == set(numberplan.COUNTRY_CODES)


def test_country_by_number():
    assert country_of("+86 10 1234567") == "Китай"
    assert country_of("810861012345678") == "Китай"
    assert country_of("0090 212 1234567") == "Турция"
    assert country_of("+380441234567") == "Украина"
    assert country_of("+1 212 5551234") == "США и Канада"
    assert country_of("+870123456789") == "служебный (спутниковая связь)"


def test_russia_kazakhstan_abkhazia_and_unknown():
    assert country_of("89271234567") == "Россия"
    assert country_of("+77012345678") == "Казахстан"
    assert country_of("+79401234567") == "Абхазия"
    assert country_of("1001") == "" and country_of("") == "" and country_of("ANONYMOUS") == ""
