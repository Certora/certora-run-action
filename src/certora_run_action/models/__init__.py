from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """The base of the models. They are frozen and ignore unknown fields."""

    model_config = ConfigDict(frozen=True, extra="ignore")
