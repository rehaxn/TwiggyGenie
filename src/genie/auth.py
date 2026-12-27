"""Local accounts and revocable, per-user bearer sessions."""

import hashlib
import secrets
import time
from threading import BoundedSemaphore
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator, model_validator
from sqlalchemy import JSON, Column, ForeignKey, Integer, LargeBinary, MetaData, String, Table, select
from sqlalchemy.exc import IntegrityError

from .parser import allergen_names


metadata = MetaData()
users = Table(
    "users", metadata,
    Column("id", String(36), primary_key=True),
    Column("email", String(254), nullable=False, unique=True),
    Column("salt", LargeBinary, nullable=False),
    Column("password_hash", LargeBinary, nullable=False),
    Column("profile", JSON, nullable=False),
)
tokens = Table(
    "tokens", metadata,
    Column("digest", LargeBinary, primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
    Column("expires_at", Integer, nullable=False),
)
router = APIRouter(prefix="/api", tags=["accounts"])
_bearer = HTTPBearer(auto_error=False)
_hash_slots = BoundedSemaphore(3)
_ttl = 24 * 3600


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


Diet = Literal["veg", "nonveg", "eggetarian", "jain"]
Allergens = Annotated[list[str], Field(max_length=32)]
Budget = Annotated[int, Field(gt=0, strict=True)]


class EvalProfile(_Input):
    city: Literal["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"]
    diet: Diet
    allergens: Allergens
    budget: Budget = 500

    @field_validator("city", mode="before")
    @classmethod
    def normalize_city(cls, value):
        return value.strip().title() if isinstance(value, str) else value

    @field_validator("allergens")
    @classmethod
    def normalize_allergens(cls, names):
        return sorted({label for name in names for label in allergen_names(name.casefold())})


class Profile(EvalProfile):
    address: str = Field(default="", max_length=500)
    diet: Diet = "nonveg"
    allergens: Allergens = Field(default_factory=list)
    lat: float | None = Field(default=None, ge=-90, le=90, strict=True)
    lng: float | None = Field(default=None, ge=-180, le=180, strict=True)

    @model_validator(mode="after")
    def location_pair(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply both lat and lng or neither")
        return self


class Credentials(_Input):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: SecretStr = Field(min_length=8, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, email):
        return email.casefold()


class Signup(Credentials):
    profile: Profile


def _hash(password: SecretStr, salt: bytes) -> bytes:
    # Bound simultaneous memory use to approximately 3 × 32 MiB per worker.
    with _hash_slots:
        return hashlib.scrypt(
            password.get_secret_value().encode(), salt=salt, n=2**15, r=8, p=3,
            maxmem=64 * 1024**2, dklen=32,
        )


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def issue_token(conn, user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    conn.execute(tokens.insert().values(
        digest=_digest(token), user_id=user_id, expires_at=int(time.time()) + _ttl,
    ))
    return token


def current_user(
    request: Request,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    if auth:
        with request.app.state.engine.connect() as conn:
            user_id = conn.scalar(select(tokens.c.user_id).where(
                tokens.c.digest == _digest(auth.credentials),
                tokens.c.expires_at > int(time.time()),
            ))
            if user_id:
                return user_id
    raise HTTPException(401, "Missing or invalid bearer token", headers={"WWW-Authenticate": "Bearer"})


def get_profile(conn, user_id: str, *, editing: bool = False) -> dict:
    # Keep the checked restrictions stable until the checkout transaction commits.
    # SQLite already serializes writers and ignores FOR SHARE / FOR UPDATE.
    statement = select(users.c.profile).where(users.c.id == user_id)
    return conn.execute(statement.with_for_update(read=not editing)).scalar_one()


@router.post("/signup", status_code=201)
def signup(request: Request, body: Signup) -> dict[str, str]:
    user_id = str(uuid4())
    salt = secrets.token_bytes(16)
    hashed = _hash(body.password, salt)
    try:
        with request.app.state.engine.begin() as conn:
            conn.execute(users.insert().values(
                id=user_id, email=body.email, salt=salt, password_hash=hashed,
                profile=body.profile.model_dump(exclude_none=True),
            ))
            return {"token": issue_token(conn, user_id)}
    except IntegrityError:
        raise HTTPException(409, "Account already exists") from None


@router.post("/eval/token")
def eval_token(request: Request, body: EvalProfile) -> dict[str, str]:
    """Create an isolated evaluator account with bearer-only access."""
    user_id = str(uuid4())
    with request.app.state.engine.begin() as conn:
        # An empty verifier disables password login without a separate schema.
        conn.execute(users.insert().values(
            id=user_id, email=f"{user_id}@eval.invalid", salt=secrets.token_bytes(16),
            password_hash=b"", profile=body.model_dump() | {"address": ""},
        ))
        return {"token": issue_token(conn, user_id)}


@router.post("/login")
def login(request: Request, body: Credentials) -> dict[str, str]:
    with request.app.state.engine.connect() as conn:
        user = conn.execute(select(users).where(users.c.email == body.email)).first()
    # Perform the same expensive operation even when no account matches.
    candidate = _hash(body.password, user.salt if user else bytes(16))
    if user is None or not user.password_hash or not secrets.compare_digest(candidate, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    with request.app.state.engine.begin() as conn:
        return {"token": issue_token(conn, user.id)}


@router.get("/profile", response_model=Profile, response_model_exclude_none=True)
def read_profile(request: Request, user_id: Annotated[str, Depends(current_user)]):
    with request.app.state.engine.connect() as conn:
        return get_profile(conn, user_id)


@router.patch("/profile", response_model=Profile, response_model_exclude_none=True)
def update_profile(
    request: Request, body: dict, user_id: Annotated[str, Depends(current_user)],
):
    from .commerce import carts

    with request.app.state.engine.begin() as conn:
        if conn.dialect.name == "sqlite":
            # Acquire the writer lock before merging a partial profile.
            conn.execute(users.update().where(users.c.id == user_id).values(profile=users.c.profile))
        profile = get_profile(conn, user_id, editing=True)
        if (("city" in body and body["city"] != profile["city"])
                or ("address" in body and body["address"] != profile["address"])):
            profile.pop("lat", None)
            profile.pop("lng", None)
        try:
            if ("lat" in body) != ("lng" in body):
                raise HTTPException(422, "Supply both lat and lng or neither")
            updated = Profile.model_validate(profile | body).model_dump(exclude_none=True)
        except ValidationError as error:
            raise HTTPException(422, error.errors(include_input=False, include_context=False)) from None
        conn.execute(users.update().where(users.c.id == user_id).values(profile=updated))
        conn.execute(carts.update().where(carts.c.user_id == user_id).values(confirmation=None))
        return updated
