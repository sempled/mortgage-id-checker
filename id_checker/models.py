"""The data that moves through a check."""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Application(BaseModel):
    """The parts of a mortgage application this demo collects."""

    model_config = ConfigDict(str_strip_whitespace=True)

    first_names: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    date_of_birth: date
    address_line: str = Field(min_length=1, max_length=200)
    town: str = Field(min_length=1, max_length=100)
    postcode: str = Field(pattern=r"^(?i:[A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})$")
    property_value: Decimal = Field(gt=0, le=100_000_000)
    loan_amount: Decimal = Field(gt=0, le=100_000_000)

    @model_validator(mode="after")
    def loan_fits_property(self) -> Self:
        if self.loan_amount > self.property_value:
            raise ValueError("The loan cannot be more than the property value.")
        return self


class DocumentReading(BaseModel):
    """What the AI model saw on the document. This is also the output schema sent to Claude.

    It holds observations only. There is deliberately no "is this valid?" field.
    """

    document_type: Literal["uk_passport", "uk_driving_licence", "other"]
    document_description: str = Field(
        description="What the image shows, such as 'French passport' or 'utility bill'."
    )
    issuing_country_code: str | None = Field(
        description="Three-letter issuing state code printed on a passport, otherwise null."
    )
    first_names: str | None = Field(
        description="All given names as printed, without a title such as MR or MRS."
    )
    last_name: str | None
    date_of_birth: date | None
    expiry_date: date | None = Field(
        description="Passport expiry date, or field 4b on a driving licence."
    )
    document_number: str | None = Field(
        description="Passport number, or field 5 on a driving licence, without spaces."
    )
    address: str | None = Field(
        description="Field 8 on a driving licence, including the postcode. Null for a passport."
    )
    mrz_lines: list[str] = Field(
        description="The machine-readable lines at the foot of a passport, copied exactly "
        "including every < character. Empty if there are none."
    )
    image_problems: list[
        Literal["blurred", "glare", "cropped", "obscured", "photo_of_screen", "appears_edited"]
    ]


class Status(StrEnum):
    PASS = "pass"
    REVIEW = "review"
    FAIL = "fail"


class Check(BaseModel):
    """One rule, its result and the two values it compared."""

    name: str
    status: Status
    detail: str
    application_value: str | None = None
    document_value: str | None = None


class Decision(StrEnum):
    ACCEPTED = "accepted"
    NEEDS_REVIEW = "needs_review"
    REJECTED = "rejected"


class CheckReport(BaseModel):
    decision: Decision
    summary: str
    document_type: str
    document_number_masked: str | None
    read_by: str
    checks: list[Check]
