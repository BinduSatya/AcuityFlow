from pydantic import BaseModel, Field, field_validator


class KnowledgeFinding(BaseModel):
    claim: str
    source_ids: list[str] = Field(default_factory=list)

    @field_validator("source_ids", mode="before")
    @classmethod
    def null_to_empty(cls, value: object) -> object:
        return [] if value is None else value


class KnowledgeAnswer(BaseModel):
    answer: str
    findings: list[KnowledgeFinding] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)

    @field_validator("findings", "missing_information", mode="before")
    @classmethod
    def null_lists_to_empty(cls, value: object) -> object:
        return [] if value is None else value
