import base64
import json
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class EnvelopeKMS:
    """
    Implements FIPS-aligned Envelope Encryption (Master KEK -> per-record DEK)
    using AES-256-GCM authenticated encryption.
    """

    def __init__(self):
        self.kek_version = os.getenv("MASTER_KEK_VERSION", "kek-v1")
        raw_kek = os.getenv("MASTER_KEK", "")
        if not raw_kek:
            raise RuntimeError("MASTER_KEK environment variable is required")

        kek_bytes = base64.b64decode(raw_kek)
        if len(kek_bytes) != 32:
            raise RuntimeError("MASTER_KEK must decode to exactly 32 bytes (256-bit AES)")
        self._kek_cipher = AESGCM(kek_bytes)

        prev_kek = os.getenv("MASTER_KEK_PREVIOUS", "")
        self._prev_kek_version = os.getenv("MASTER_KEK_PREVIOUS_VERSION", "kek-v0")
        self._prev_kek_cipher = (
            AESGCM(base64.b64decode(prev_kek)) if prev_kek else None
        )

    def encrypt_payload(self, plaintext: str | bytes, context_aad: str = "platform-showcase") -> str:
        data = plaintext.encode("utf-8") if isinstance(plaintext, str) else plaintext
        aad = context_aad.encode("utf-8")

        dek = AESGCM.generate_key(bit_length=256)
        data_nonce = os.urandom(12)
        ciphertext = AESGCM(dek).encrypt(data_nonce, data, aad)

        kek_nonce = os.urandom(12)
        wrapped_dek = self._kek_cipher.encrypt(kek_nonce, dek, aad)

        envelope = {
            "alg": "AES-256-GCM-ENVELOPE",
            "kek_version": self.kek_version,
            "kek_nonce": base64.b64encode(kek_nonce).decode("ascii"),
            "wrapped_dek": base64.b64encode(wrapped_dek).decode("ascii"),
            "data_nonce": base64.b64encode(data_nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii"),
        }
        return json.dumps(envelope)

    def decrypt_payload(self, envelope_json: str, context_aad: str = "platform-showcase") -> str:
        env = json.loads(envelope_json)
        aad = context_aad.encode("utf-8")

        version = env.get("kek_version")
        if version == self.kek_version:
            kek_cipher = self._kek_cipher
        elif self._prev_kek_cipher and version == self._prev_kek_version:
            kek_cipher = self._prev_kek_cipher
        else:
            raise ValueError(f"Unsupported or retired KEK version: {version}")

        dek = kek_cipher.decrypt(
            base64.b64decode(env["kek_nonce"]),
            base64.b64decode(env["wrapped_dek"]),
            aad,
        )

        plaintext_bytes = AESGCM(dek).decrypt(
            base64.b64decode(env["data_nonce"]),
            base64.b64decode(env["ciphertext"]),
            aad,
        )
        return plaintext_bytes.decode("utf-8")

    def rotate_envelope(self, envelope_json: str, context_aad: str = "platform-showcase") -> str:
        plaintext = self.decrypt_payload(envelope_json, context_aad=context_aad)
        return self.encrypt_payload(plaintext, context_aad=context_aad)
