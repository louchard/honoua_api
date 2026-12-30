"""039: validated blocks shared by the draft and the final form."""

import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
    SecretStr,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

Text = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=200,
        pattern=r"^[^\x00-\x1f\x7f]+$",
    ),
]
Month = Annotated[int, Field(strict=True, ge=1, le=12)]


class Input(BaseModel, extra="forbid"):
    pass


class Proof(Input):
    email: EmailStr
    business_id: str = Field(max_length=64)
    invitation: SecretStr = Field(min_length=1, max_length=2048)


class Identity(Input):
    legal_name: Text
    display_name: Text
    first_name: Text
    last_name: Text
    phone: Text | None = Field(None, max_length=32, pattern=r"^\+?[0-9(). -]+$")

    @field_validator("phone")
    @classmethod
    def phone_length(cls, value):
        if value is not None and not 6 <= sum(x.isdigit() for x in value) <= 15:
            raise ValueError("Invalid telephone")
        return value


class Address(Input):
    street: Text
    complement: Text | None = None
    postal_code: Text = Field(max_length=16, pattern=r"^[A-Za-z0-9][A-Za-z0-9 -]*$")
    locality: Text = Field(max_length=150)
    country: str = Field(pattern=r"^[A-Z]{2}$")

    @model_validator(mode="after")
    def check_address(self):
        if not any(x.isalpha() for x in self.street) or not any(
            x.isdigit() for x in self.street
        ):
            raise ValueError("Number and street required")
        if self.country == "FR" and not re.fullmatch(r"[0-9]{5}", self.postal_code):
            raise ValueError("French postal code")
        if not any(x.isalpha() for x in self.locality):
            raise ValueError("Invalid locality")
        return self


class Activity(Input):
    position: Text
    activity: Text
    service_type: Text | None = None


class Container(Input):
    kind: Literal["pallet", "crate", "individual", "other"]
    label: Text | None = None
    reusable: StrictBool | None = None

    @model_validator(mode="after")
    def known(self):
        if self.kind == "other" and not self.label:
            raise ValueError("Name the container")
        return self


class Transport(Input):
    mode: Literal["own_vehicle", "carrier", "partner"]
    vehicle: Text | None = None
    energy: Text | None = None


class Logistics(Input):
    containers: list[Container] = Field(min_length=1, max_length=30)
    transport: list[Transport] = Field(min_length=1, max_length=20)


class Item(Input):
    category: Text = Field(max_length=120)
    family: Text
    product: Text
    variety: Text | None = None
    months: list[Month] = Field(default_factory=list, max_length=12)
    show_product: StrictBool = False
    show_variety: StrictBool = False
    show_months: StrictBool = False

    @model_validator(mode="after")
    def selection(self):
        if len(set(self.months)) != len(self.months):
            raise ValueError("Duplicate month")
        if (self.show_variety and not self.variety) or (
            self.show_months and not self.months
        ):
            raise ValueError("No matching information")
        if not self.show_product and (self.show_variety or self.show_months):
            raise ValueError("Select the product first")
        return self


class Visibility(Input):
    visible: StrictBool = False
    public_area: Text | None = None
    public_contact: EmailStr | None = None

    @model_validator(mode="after")
    def opt_in(self):
        if not self.visible and (self.public_area or self.public_contact):
            raise ValueError("Explicit publication required")
        return self


class Blocks(Input):
    identity: Identity | None = None
    address: Address | None = None
    activity: Activity | None = None
    logistics: Logistics | None = None
    catalog: list[Item] = Field(default_factory=list, max_length=100)
    visibility: Visibility = Field(default_factory=Visibility)


class Profile(Blocks):
    identity: Identity
    address: Address
    activity: Activity
    logistics: Logistics


class Revision(Proof):
    revision: UUID | None


class SaveDraft(Revision):
    blocks: Blocks


class Registration(Revision):
    password: SecretStr = Field(min_length=12, max_length=128)
    profile: Profile
    reviewed: StrictBool

    @field_validator("reviewed")
    @classmethod
    def confirmed(cls, value):
        if not value:
            raise ValueError("Review required")
        return value

    @property
    def display_name(self):
        return self.profile.identity.display_name


class Update(Input):
    revision: UUID | None
    profile: Profile


class Coordinates(Input):
    revision: UUID
    latitude: float = Field(strict=True, ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(strict=True, ge=-180, le=180, allow_inf_nan=False)
    confirmed: StrictBool

    @field_validator("confirmed")
    @classmethod
    def explicit(cls, value):
        if not value:
            raise ValueError("Confirmation required")
        return value


# Dedicated outbound allowlist, including every nested object.
class PublicItem(BaseModel):
    product: str
    variety: str | None = None
    months: list[Month] | None = None


class PublicProfile(BaseModel):
    display_name: str
    activity: str | None = None
    role: Literal["producer", "wholesaler", "store", "transformer", "restaurateur"]
    source: Literal["declared"]
    public_area: str | None = None
    public_contact: str | None = None
    items: list[PublicItem]


PartnerRole = Literal["producer", "wholesaler", "store", "transformer", "restaurateur"]


class Created(BaseModel):
    id: str
    role: PartnerRole
    display_name: str


class DraftResponse(BaseModel):
    role: PartnerRole
    revision: UUID | None
    blocks: Blocks


class Pending(BaseModel):
    complete: Literal[False]
    revision: UUID | None
    legacy: dict
    incomplete_profile: dict | None = None


class Location(BaseModel):
    latitude: float
    longitude: float
    source: Literal["partner_confirmed"]


class PrivateProfile(BaseModel):
    complete: Literal[True]
    revision: UUID
    id: str
    role: PartnerRole
    email: str
    business_id: str
    source: Literal["declared"]
    profile: Profile
    coordinates: Location | None
