"""Application-owned external capabilities; SDKs and model objects stay outside."""

from typing import Protocol


class Calculator(Protocol):
    def calculate(self, work: dict) -> dict: ...


class Queue(Protocol):
    def send(self, ident: str) -> None: ...


class StateTransaction(Protocol):
    def execute(self, action): ...
