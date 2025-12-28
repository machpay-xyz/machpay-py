"""Tests for MachPayClient."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from solders.keypair import Keypair
from solders.pubkey import Pubkey

from machpay.client import MachPayClient
from machpay.config import MachPayConfig


@pytest.fixture
def mock_keypair() -> Keypair:
    """Create a test keypair."""
    return Keypair()


@pytest.fixture
def mock_config(mock_keypair: Keypair) -> MachPayConfig:
    """Create a test config with a valid keypair."""
    return MachPayConfig(
        agent_secret=str(mock_keypair),
        network="devnet",
        rpc_url="https://api.devnet.solana.com",
    )


class TestMachPayClientInit:
    """Test MachPayClient initialization."""

    def test_init_with_config(self, mock_config: MachPayConfig):
        """Client initializes with config."""
        client = MachPayClient(mock_config)
        
        assert client.config == mock_config
        assert client.keypair is not None
        assert client.pubkey is not None
        assert client._initialized is False

    def test_from_env(self, mock_keypair: Keypair):
        """Client can be created from environment."""
        import os
        
        with patch.dict(os.environ, {"MACHPAY_AGENT_SECRET": str(mock_keypair)}):
            client = MachPayClient.from_env()
            
            assert client.config.agent_secret == str(mock_keypair)
            assert client.pubkey == mock_keypair.pubkey()

    def test_address_property(self, mock_config: MachPayConfig, mock_keypair: Keypair):
        """Address property returns Base58 string."""
        client = MachPayClient(mock_config)
        
        assert client.address == str(mock_keypair.pubkey())
        assert len(client.address) > 30  # Solana addresses are ~44 chars

    def test_info_method(self, mock_config: MachPayConfig):
        """Info method returns client state."""
        client = MachPayClient(mock_config)
        info = client.info()
        
        assert "address" in info
        assert "network" in info
        assert info["network"] == "devnet"
        assert info["initialized"] is False

    def test_repr(self, mock_config: MachPayConfig):
        """Client has readable repr."""
        client = MachPayClient(mock_config)
        repr_str = repr(client)
        
        assert "MachPayClient" in repr_str
        assert "devnet" in repr_str


class TestMachPayClientContextManager:
    """Test async context manager."""

    @pytest.mark.asyncio
    async def test_context_manager_initializes(self, mock_config: MachPayConfig):
        """Context manager initializes client."""
        async with MachPayClient(mock_config) as client:
            assert client._initialized is True
            assert client._rpc is not None
            assert client._http is not None

    @pytest.mark.asyncio
    async def test_context_manager_closes(self, mock_config: MachPayConfig):
        """Context manager closes connections on exit."""
        client = MachPayClient(mock_config)
        
        async with client:
            pass
        
        assert client._initialized is False
        assert client._rpc is None
        assert client._http is None

    @pytest.mark.asyncio
    async def test_rpc_property_before_init_raises(self, mock_config: MachPayConfig):
        """Accessing RPC before init raises RuntimeError."""
        client = MachPayClient(mock_config)
        
        with pytest.raises(RuntimeError, match="not initialized"):
            _ = client.rpc

    @pytest.mark.asyncio
    async def test_http_property_before_init_raises(self, mock_config: MachPayConfig):
        """Accessing HTTP before init raises RuntimeError."""
        client = MachPayClient(mock_config)
        
        with pytest.raises(RuntimeError, match="not initialized"):
            _ = client.http


class TestMachPayClientPayments:
    """Test payment signing methods."""

    def test_sign_payment(self, mock_config: MachPayConfig):
        """sign_payment returns 64-byte signature."""
        client = MachPayClient(mock_config)
        gateway = Keypair().pubkey()
        
        signature = client.sign_payment(
            gateway_id=gateway,
            amount=1_000_000,
            nonce=1,
            deadline=9999999999,
        )
        
        assert isinstance(signature, bytes)
        assert len(signature) == 64

    def test_sign_payment_deterministic(self, mock_config: MachPayConfig):
        """Same inputs produce same signature."""
        client = MachPayClient(mock_config)
        gateway = Keypair().pubkey()
        
        sig1 = client.sign_payment(gateway, 1000, 1, 9999999999)
        sig2 = client.sign_payment(gateway, 1000, 1, 9999999999)
        
        assert sig1 == sig2

    def test_sign_payment_different_nonce(self, mock_config: MachPayConfig):
        """Different nonces produce different signatures."""
        client = MachPayClient(mock_config)
        gateway = Keypair().pubkey()
        
        sig1 = client.sign_payment(gateway, 1000, 1, 9999999999)
        sig2 = client.sign_payment(gateway, 1000, 2, 9999999999)
        
        assert sig1 != sig2

    def test_create_payment_intent(self, mock_config: MachPayConfig):
        """create_payment_intent returns signature and intent."""
        client = MachPayClient(mock_config)
        gateway = Keypair().pubkey()
        
        sig, intent = client.create_payment_intent(
            gateway_id=gateway,
            amount=5000,
            nonce=10,
            ttl_seconds=60,
        )
        
        assert len(sig) == 64
        assert intent.amount == 5000
        assert intent.nonce == 10
        assert intent.gateway_id == gateway
        assert intent.agent_pubkey == client.pubkey


class TestMachPayClientBalance:
    """Test balance methods."""

    @pytest.mark.asyncio
    async def test_get_balance(self, mock_config: MachPayConfig):
        """get_balance returns SOL amount."""
        client = MachPayClient(mock_config)
        
        # Mock the RPC response
        mock_response = MagicMock()
        mock_response.value = 1_500_000_000  # 1.5 SOL in lamports
        
        with patch.object(client, "_rpc") as mock_rpc:
            client._initialized = True
            mock_rpc.get_balance = AsyncMock(return_value=mock_response)
            
            balance = await client.get_balance()
        
        assert balance == 1.5

    @pytest.mark.asyncio
    async def test_get_balance_lamports(self, mock_config: MachPayConfig):
        """get_balance_lamports returns raw lamports."""
        client = MachPayClient(mock_config)
        
        mock_response = MagicMock()
        mock_response.value = 2_000_000_000
        
        with patch.object(client, "_rpc") as mock_rpc:
            client._initialized = True
            mock_rpc.get_balance = AsyncMock(return_value=mock_response)
            
            lamports = await client.get_balance_lamports()
        
        assert lamports == 2_000_000_000

