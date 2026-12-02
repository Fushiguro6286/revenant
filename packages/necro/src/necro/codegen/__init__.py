"""Necromancer: safe, deterministic code generation from a Grave Model.

Captured strings reach generated Python only through `lit()`, which emits an inert
`repr`-based literal. Nothing here evaluates, compiles or executes captured data.
"""

from necro.codegen.render import generate, lit, make_env

__all__ = ["generate", "lit", "make_env"]
