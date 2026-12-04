from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self
from unicodedata import category, normalize

from pydantic import Field, HttpUrl, model_validator

from haqmera.core.localization import Locale
from haqmera.schemas.common import StrictModel

OfficeKind = Literal["labour", "harassment", "social_security", "pension", "mines", "legal_aid", "workers_welfare"]
_DATA = Path(__file__).resolve().parents[1] / "legal" / "data" / "offices.json"


def words(text: str) -> str:
    text = normalize("NFKC", text).casefold().translate(str.maketrans("يكى", "یکی"))
    return " ".join("".join(char if char.isalnum() else " " for char in text if category(char) != "Mn").split())


def _government_source(url: HttpUrl) -> bool:
    return url.scheme == "https" and bool(url.host and url.host.endswith(".gov.pk"))


class Citation(StrictModel):
    source_url: HttpUrl
    retrieved_on: date
    verification_status: Literal["verified", "unverified"] = "verified"


class Office(Citation):
    id: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    kind: OfficeKind
    verification_status: Literal["verified", "unverified"]
    name_en: str
    name_ur: str
    name_roman: str
    name_pa: str
    address: str | None = None
    address_ur: str | None = None
    district: str
    district_ur: str
    district_aliases: tuple[str, ...] = ()
    phone: str | None = None
    verification_note: str | None = None
    phone_source_url: HttpUrl | None = None

    @model_validator(mode="after")
    def check_verified(self) -> Self:
        if self.verification_status == "verified":
            if not self.address or not self.address_ur or not _government_source(self.source_url):
                raise ValueError("Verified entries require an official source and a localized address")
            if self.phone_source_url is not None and not _government_source(self.phone_source_url):
                raise ValueError("A separate phone source must be official")
        return self

    @property
    def destination(self) -> str:
        return f"{self.name_en}, {self.address}, Punjab, Pakistan"

    def display_name(self, locale: Locale) -> str:
        return {
            "en": self.name_en,
            "ur": self.name_ur,
            "ur-roman": self.name_roman,
            "pa": self.name_pa,
        }[locale.key]

    def matches(self, district: str) -> bool:
        normalized = words(district)
        return normalized in {words(item) for item in (self.district, self.district_ur, *self.district_aliases)}


class Directory(StrictModel):
    offices: tuple[Office, ...]

    @model_validator(mode="after")
    def unique_ids(self) -> Self:
        if len({office.id for office in self.offices}) != len(self.offices):
            raise ValueError("Duplicate office ID")
        return self

    def verified(self, district: str | None, kind: OfficeKind | None) -> tuple[Office, ...]:
        return tuple(
            office
            for office in self.offices
            if office.verification_status == "verified"
            and (district is None or office.matches(district))
            and (kind is None or office.kind == kind)
        )


@lru_cache(maxsize=1)
def load_directory() -> Directory:
    return Directory.model_validate_json(_DATA.read_bytes())
