from typing import Literal

from pydantic import BaseModel, ConfigDict

Transport = Literal["http", "mqtt"]
Direction = Literal["device->cloud", "cloud->device", "app->cloud", "cloud->app"]
Mode = Literal["pre-mortem", "post-mortem"]
LlmBackend = Literal["bedrock", "anthropic", "replay", "none"]
Stage = Literal["exhume", "decipher", "prove", "resurrect"]


class Strict(BaseModel):
    """Base for every contract model: unknown keys are errors, so drift is caught early."""

    model_config = ConfigDict(extra="forbid")
