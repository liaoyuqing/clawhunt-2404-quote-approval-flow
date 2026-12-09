"""Backwards-compatible import path: the seam lives in app.iam.directory."""

from app.iam.directory import (
    DirectoryProtocol,
    HttpIamDirectory,
    IamDirectory,
    InMemoryDirectory,
    Principal,
)

__all__ = [
    "DirectoryProtocol",
    "HttpIamDirectory",
    "IamDirectory",
    "InMemoryDirectory",
    "Principal",
]
