"""Tests for MachPay SDK configuration."""

import os
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from machpay.config import MachPayConfig


class TestMachPayConfig:
    """Test MachPayConfig loading and validation."""

    def test_from_env_with_required_secret(self):
        """Config loads successfully with agent_secret set."""
        env = {
            "MACHPAY_AGENT_SECRET": "5testSecretKey123456789012345678901234567890123",
        }
        with patch.dict(os.environ, env, clear=False):
            config = MachPayConfig.from_env()
            
            assert config.agent_secret == env["MACHPAY_AGENT_SECRET"]
            assert config.gateway_url is None
            assert config.receiver_url == "https://telemetry.machpay.xyz"
            assert config.rpc_url == "https://api.devnet.solana.com"
            assert config.network == "devnet"

    def test_from_env_missing_secret_raises(self):
        """Config raises ValidationError if agent_secret is missing."""
        env = {}
        with patch.dict(os.environ, env, clear=True):
            # Remove any existing MACHPAY_ vars
            for key in list(os.environ.keys()):
                if key.startswith("MACHPAY_"):
                    del os.environ[key]
            
            with pytest.raises(ValidationError) as exc_info:
                MachPayConfig.from_env()
            
            assert "agent_secret" in str(exc_info.value)

    def test_custom_urls(self):
        """Config accepts custom URLs."""
        env = {
            "MACHPAY_AGENT_SECRET": "5testSecretKey123",
            "MACHPAY_GATEWAY_URL": "http://localhost:8080",
            "MACHPAY_RECEIVER_URL": "http://localhost:9090",
            "MACHPAY_RPC_URL": "http://localhost:8899",
        }
        with patch.dict(os.environ, env, clear=False):
            config = MachPayConfig.from_env()
            
            assert config.gateway_url == "http://localhost:8080"
            assert config.receiver_url == "http://localhost:9090"
            assert config.rpc_url == "http://localhost:8899"

    def test_gateway_url_optional(self):
        """gateway_url defaults to None when not set."""
        env = {
            "MACHPAY_AGENT_SECRET": "5testSecretKey123",
        }
        with patch.dict(os.environ, env, clear=False):
            config = MachPayConfig.from_env()
            
            assert config.gateway_url is None

    def test_direct_instantiation(self):
        """Config can be instantiated directly with kwargs."""
        config = MachPayConfig(
            agent_secret="my-secret-key",
            gateway_url="https://gateway.example.com",
            receiver_url="https://receiver.example.com",
            rpc_url="https://rpc.example.com",
        )
        
        assert config.agent_secret == "my-secret-key"
        assert config.gateway_url == "https://gateway.example.com"
        assert config.receiver_url == "https://receiver.example.com"
        assert config.rpc_url == "https://rpc.example.com"


class TestMachPayConfigNetwork:
    """Test network configuration."""

    def test_default_network_is_devnet(self):
        """Default network is devnet."""
        config = MachPayConfig(agent_secret="test-key")
        
        assert config.network == "devnet"
        assert config.is_devnet is True
        assert config.is_mainnet is False

    def test_mainnet_network(self):
        """Mainnet network configuration."""
        env = {
            "MACHPAY_AGENT_SECRET": "test-key",
            "MACHPAY_NETWORK": "mainnet-beta",
        }
        with patch.dict(os.environ, env, clear=False):
            config = MachPayConfig.from_env()
            
            assert config.network == "mainnet-beta"
            assert config.is_mainnet is True
            assert config.is_devnet is False

    def test_testnet_network(self):
        """Testnet network configuration."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="testnet",
        )
        
        assert config.network == "testnet"
        assert config.is_mainnet is False
        assert config.is_devnet is False

    def test_localnet_network(self):
        """Localnet network configuration."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="localnet",
        )
        
        assert config.network == "localnet"
        assert config.is_localnet is True

    def test_invalid_network_raises(self):
        """Invalid network raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            MachPayConfig(
                agent_secret="test-key",
                network="invalid-network",
            )
        
        assert "Invalid network" in str(exc_info.value)

    def test_rpc_url_auto_set_for_mainnet(self):
        """RPC URL is auto-set when network is mainnet."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="mainnet-beta",
        )
        
        assert config.rpc_url == "https://api.mainnet-beta.solana.com"

    def test_rpc_url_auto_set_for_testnet(self):
        """RPC URL is auto-set when network is testnet."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="testnet",
        )
        
        assert config.rpc_url == "https://api.testnet.solana.com"

    def test_rpc_url_auto_set_for_localnet(self):
        """RPC URL is auto-set when network is localnet."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="localnet",
        )
        
        assert config.rpc_url == "http://localhost:8899"

    def test_custom_rpc_url_overrides_default(self):
        """Custom RPC URL overrides network default."""
        config = MachPayConfig(
            agent_secret="test-key",
            network="mainnet-beta",
            rpc_url="https://my-custom-rpc.com",
        )
        
        assert config.rpc_url == "https://my-custom-rpc.com"

    def test_network_from_env(self):
        """Network can be set from environment variable."""
        env = {
            "MACHPAY_AGENT_SECRET": "test-key",
            "MACHPAY_NETWORK": "testnet",
        }
        with patch.dict(os.environ, env, clear=False):
            config = MachPayConfig.from_env()
            
            assert config.network == "testnet"
