"""Typed exceptions and input/series validation utilities for Module 2 EDA."""

from __future__ import annotations

import math
from collections.abc import Iterable

import numpy as np
import pandas as pd

from urbanpulse.eda.models import DatasetScope


class EdaError(ValueError):
    """Base error for Exploratory Data Intelligence validation failures."""


class UnsupportedScopeError(EdaError):
    """Raised when a requested dataset scope is not in the explicit allowlist."""


class InvalidColumnError(EdaError):
    """Raised when a requested column does not exist or is not allowed."""


class EmptyDatasetError(EdaError):
    """Raised when an operation requires rows on an empty dataset."""


class InsufficientSampleError(EdaError):
    """Raised when valid observations fall below the minimum required sample size."""


class NonNumericColumnError(EdaError):
    """Raised when a numeric statistical method receives non-numeric values."""


def validate_scope(scope: str | DatasetScope) -> DatasetScope:
    """Validate and coerce a dataset scope string against the allowlist."""
    if isinstance(scope, DatasetScope):
        return scope
    try:
        return DatasetScope(str(scope).strip().lower())
    except ValueError as exc:
        allowed = ", ".join(s.value for s in DatasetScope)
        raise UnsupportedScopeError(
            f"Unsupported dataset scope '{scope}'. Allowed scopes: {allowed}."
        ) from exc


def validate_columns_present(
    df: pd.DataFrame,
    columns: Iterable[str],
    *,
    allowlist: set[str] | None = None,
) -> list[str]:
    """Ensure requested columns exist in `df` and (optionally) match an allowlist."""
    col_list = list(columns)
    missing = [c for c in col_list if c not in df.columns]
    if missing:
        raise InvalidColumnError(
            f"Column(s) not found in dataset schema: {', '.join(missing)}."
        )
    if allowlist is not None:
        disallowed = [c for c in col_list if c not in allowlist]
        if disallowed:
            raise InvalidColumnError(
                f"Column(s) not permitted by allowlist: {', '.join(disallowed)}."
            )
    return col_list


def validate_non_empty(df: pd.DataFrame, context: str = "dataset") -> None:
    """Raise EmptyDatasetError if DataFrame has zero rows."""
    if df.empty:
        raise EmptyDatasetError(f"Cannot compute EDA statistics on empty {context}.")


def validate_numeric_series(series: pd.Series, name: str = "value") -> pd.Series:
    """Validate that a Series is numeric (preserving NaNs, flagging non-finite values)."""
    if pd.api.types.is_bool_dtype(series):
        raise NonNumericColumnError(
            f"Column '{name}' is boolean; expected a continuous numeric column."
        )
    if not pd.api.types.is_numeric_dtype(series):
        converted = pd.to_numeric(series, errors="coerce")
        non_null_orig = int(series.notna().sum())
        non_null_conv = int(converted.notna().sum())
        if non_null_orig > 0 and non_null_conv == 0:
            raise NonNumericColumnError(
                f"Column '{name}' contains non-numeric values and cannot be coerced."
            )
        series = converted
    return series.astype("float64")


def check_min_sample_size(valid_count: int, minimum: int, context: str) -> None:
    """Raise InsufficientSampleError when valid observations are below minimum."""
    if valid_count < minimum:
        raise InsufficientSampleError(
            f"{context} requires at least {minimum} valid observations, got {valid_count}."
        )


def is_constant_series(values: np.ndarray) -> bool:
    """Return True if all finite values in `values` are identical (zero variance)."""
    finite = values[np.isfinite(values)]
    if finite.size <= 1:
        return True
    return bool(np.nanmin(finite) == np.nanmax(finite))


def safe_float(value: object, digits: int = 6) -> float | None:
    """Convert scalar to JSON-safe finite Python float or None."""
    if value is None:
        return None
    try:
        fval = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fval):
        return None
    return round(fval, digits)
