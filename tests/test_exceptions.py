"""Tests for MachPay exceptions."""

from __future__ import annotations

import pytest

from machpay.exceptions import (
    InsufficientFundsError,
    MachPayError,
    PaymentRejectedError,
    PaymentRequiredError,
)


class TestMachPayError:
    """Test base exception class."""

    def test_basic_error(self) -> None:
        """Test basic error creation."""
        error = MachPayError("Something went wrong")
        
        assert str(error) == "Something went wrong"
        assert error.message == "Something went wrong"
        assert error.details == {}

    def test_error_with_details(self) -> None:
        """Test error with additional details."""
        error = MachPayError(
            "Payment failed",
            details={"vendor": "test", "amount": 100}
        )
        
        assert "Payment failed" in str(error)
        assert "vendor" in str(error)
        assert error.details["vendor"] == "test"

    def test_exception_hierarchy(self) -> None:
        """Test exception inheritance."""
        error = PaymentRejectedError("Rejected")
        
        assert isinstance(error, MachPayError)
        assert isinstance(error, Exception)


class TestInsufficientFundsError:
    """Test InsufficientFundsError."""

    def test_with_amounts(self) -> None:
        """Test error with required/available amounts."""
        error = InsufficientFundsError(
            "Not enough balance",
            required=1000,
            available=500,
        )
        
        assert error.required == 1000
        assert error.available == 500
        assert error.details["required"] == 1000
        assert error.details["available"] == 500

    def test_default_amounts(self) -> None:
        """Test default amounts are zero."""
        error = InsufficientFundsError("Low balance")
        
        assert error.required == 0
        assert error.available == 0


class TestPaymentErrors:
    """Test payment-related exceptions."""

    def test_payment_required(self) -> None:
        """Test PaymentRequiredError."""
        error = PaymentRequiredError("402 Payment Required")
        
        assert isinstance(error, MachPayError)
        assert "402" in str(error)

    def test_payment_rejected(self) -> None:
        """Test PaymentRejectedError."""
        error = PaymentRejectedError(
            "Invalid signature",
            details={"nonce": "abc123"}
        )
        
        assert isinstance(error, MachPayError)
        assert error.details["nonce"] == "abc123"

    def test_catching_all_payment_errors(self) -> None:
        """Test catching all payment errors with base class."""
        from machpay.exceptions import PaymentError
        
        errors = [
            PaymentRequiredError("test"),
            PaymentRejectedError("test"),
            InsufficientFundsError("test"),
        ]
        
        for error in errors:
            assert isinstance(error, PaymentError)
            assert isinstance(error, MachPayError)


