"""Hand-written records following the REST Countries v5 shape seen in its docs
and demo response (not captured from a real key)."""


def cap(*names):
    return [{"name": n, "attributes": {"primary": i == 0}} for i, n in enumerate(names)]


def rec(common, a2, a3, official=None, alternates=(), **extra):
    return {"names": {"common": common, "official": official or common, "alternates": list(alternates)},
            "codes": {"alpha_2": a2, "alpha_3": a3}, **extra}


def lang(*names):
    return [{"name": n, "iso639_3": n[:3].lower()} for n in names]


GERMANY = rec("Germany", "DE", "DEU", "Federal Republic of Germany", ["Deutschland"],
              capitals=cap("Berlin"), population=83240525, region="Europe", subregion="Western Europe",
              currencies=[{"code": "EUR", "name": "Euro", "symbol": "€"}], languages=lang("German"),
              area={"kilometers": 357114, "miles": 137847}, timezones=["UTC+01:00"],
              borders=["AUT", "BEL", "CZE", "DNK", "FRA", "LUX", "NLD", "POL", "CHE"], calling_codes=["49"])
JAPAN = rec("Japan", "JP", "JPN", capitals=cap("Tokyo"), population=125836021, region="Asia",
            subregion="Eastern Asia", currencies=[{"code": "JPY", "name": "Japanese yen", "symbol": "¥"}],
            languages=lang("Japanese"), area={"kilometers": 377930}, timezones=["UTC+09:00"], borders=[],
            calling_codes=["81"])
BRAZIL = rec("Brazil", "BR", "BRA", "Federative Republic of Brazil", ["Brasil"], capitals=cap("Brasília"),
             population=212559409, region="Americas", subregion="South America",
             currencies=[{"code": "BRL", "name": "Brazilian real", "symbol": "R$"}], languages=lang("Portuguese"),
             area={"kilometers": 8515767}, timezones=["UTC-05:00", "UTC-04:00", "UTC-03:00"], borders=["ARG"],
             calling_codes=["55"])
# Antarctica genuinely has no capital / currencies / languages.
ANTARCTICA = rec("Antarctica", "AQ", "ATA", capitals=[], population=1000, region="Antarctic",
                 currencies=[], languages=[], area={"kilometers": 14000000}, timezones=["UTC-03:00"])
SOUTH_AFRICA = rec("South Africa", "ZA", "ZAF", capitals=cap("Pretoria", "Bloemfontein", "Cape Town"),
                   population=59308690)
INDIA = rec("India", "IN", "IND", "Republic of India", ["Bharat"], capitals=cap("New Delhi"), population=1380004385)
BIOT = rec("British Indian Ocean Territory", "IO", "IOT", capitals=cap("Diego Garcia"), population=3000)
GUINEAS = [rec("Guinea", "GN", "GIN"), rec("Guinea-Bissau", "GW", "GNB"), rec("Equatorial Guinea", "GQ", "GNQ")]
