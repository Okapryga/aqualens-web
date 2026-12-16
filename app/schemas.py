"""Pydantic request schemas terpusat untuk API AquaLens AI."""

from __future__ import annotations

from pydantic import BaseModel


class AdminSettingsPayload(BaseModel):
    skin_weight: float | None = None
    aruco_size_cm: float | None = None
    aruco_dict: str | None = None
    default_skin_engine: str | None = None
    default_eye_engine: str | None = None


class LoginPayload(BaseModel):
    username: str
    password: str


class RegisterPayload(BaseModel):
    email: str
    full_name: str
    password: str


class ProfileUpdatePayload(BaseModel):
    full_name: str
    email: str | None = None


class CreateAdminPayload(BaseModel):
    email: str
    full_name: str
    password: str


class RoleUpdatePayload(BaseModel):
    role: str
