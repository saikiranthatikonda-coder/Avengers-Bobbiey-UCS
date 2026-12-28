"""Signs the Android app on the owner's machine (APK Signature Scheme v2: Android 7 and newer; the app itself needs 8). No Java needed.
    python tools/android_sign.py <unsigned.apk> <signed.apk>      signs, then checks the result
    python tools/android_sign.py --check <signed.apk>             prints who signed it
The key is android_signing.key beside main.py: made on first use, never committed, never packed. Android accepts an update of the app
only from the same key: whoever loses the file can't update installed apps any more. Keep a copy in a safe place."""
import datetime
import hashlib
import os
import struct
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

KEY = Path(__file__).resolve().parent.parent / "android_signing.key"
MAGIC, V2, ECDSA_SHA256 = b"APK Sig Block 42", 0x7109871A, 0x0201
lp = lambda b: struct.pack("<I", len(b)) + b                       # length-prefixed


def identity(path: Path = KEY, make: bool = True):
    """(private key, certificate) from the key file; made on first use."""
    if not path.exists():
        if not make:
            raise FileNotFoundError(path.name)
        key, now = ec.generate_private_key(ec.SECP256R1()), datetime.datetime.now(datetime.timezone.utc)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "BUCS"), x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Stark Industries x Bobbiey")])
        cert = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=365 * 40)).sign(key, hashes.SHA256())
        data = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + cert.public_bytes(serialization.Encoding.PEM)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # never over an existing key
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    data = path.read_bytes()
    return serialization.load_pem_private_key(data, None), x509.load_pem_x509_certificate(data[data.index(b"-----BEGIN CERTIFICATE"):])


def parts(apk: bytes):
    """(files, signing block or b"", central directory, end record)"""
    end = apk.rfind(b"PK\x05\x06")
    if end < 0 or end + 22 + struct.unpack("<H", apk[end + 20:end + 22])[0] != len(apk):
        raise ValueError("not a complete APK")
    size, at = struct.unpack("<II", apk[end + 12:end + 20])
    if at + size != end:
        raise ValueError("the APK's list of files is not where it should be")
    start = at
    if apk[at - 16:at] == MAGIC:
        start = at - struct.unpack("<Q", apk[at - 24:at - 16])[0] - 8
    return apk[:start], apk[start:at], apk[at:end], apk[end:]


def digest(files: bytes, central: bytes, end: bytes) -> bytes:
    """Over the three parts in pieces of 1 MB; the end record counts as if there was no signing block."""
    end = end[:16] + struct.pack("<I", len(files)) + end[20:]
    all_ = [hashlib.sha256(b"\xa5" + struct.pack("<I", len(c)) + c).digest() for p in (files, central, end) for c in (p[i:i + 1048576] for i in range(0, len(p), 1048576))]
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(all_)) + b"".join(all_)).digest()


def sign(apk: bytes, key, cert) -> bytes:
    files, _, central, end = parts(apk)
    data = lp(lp(struct.pack("<I", ECDSA_SHA256) + lp(digest(files, central, end)))) + lp(lp(cert.public_bytes(serialization.Encoding.DER))) + lp(b"")
    sig = key.sign(data, ec.ECDSA(hashes.SHA256()))
    pub = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = lp(data) + lp(lp(struct.pack("<I", ECDSA_SHA256) + lp(sig))) + lp(pub)
    value = lp(lp(signer))
    pair = struct.pack("<QI", len(value) + 4, V2) + value
    size = len(pair) + 24
    block = struct.pack("<Q", size) + pair + struct.pack("<Q", size) + MAGIC
    return files + block + central + end[:16] + struct.pack("<I", len(files) + len(block)) + end[20:]


def _take(b: bytes):
    n = struct.unpack("<I", b[:4])[0]
    if n > len(b) - 4:
        raise ValueError("the signature is damaged")
    return b[4:4 + n], b[4 + n:]


def check(apk: bytes) -> str:
    """The SHA-256 of the certificate that signed it. ValueError when anything does not fit."""
    from cryptography.exceptions import InvalidSignature
    files, block, central, end = parts(apk)
    if not block:
        raise ValueError("not signed")
    p, value = block[8:-24], None
    while p:
        n, i = struct.unpack("<QI", p[:12])
        if i == V2:
            value = p[12:8 + n]
        p = p[8 + n:]
    if value is None:
        raise ValueError("not signed")
    signer = _take(_take(value)[0])[0]
    data, rest = _take(signer)
    sigs, rest = _take(rest)
    pub = _take(rest)[0]
    digests, more = _take(data)
    cert = x509.load_der_x509_certificate(_take(_take(more)[0])[0])
    if cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) != pub:
        raise ValueError("the certificate belongs to another key")
    try:
        cert.public_key().verify(_take(_take(sigs)[0][4:])[0], data, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature:
        raise ValueError("the signature is wrong") from None
    if _take(_take(digests)[0][4:])[0] != digest(files, central, end):
        raise ValueError("the file was changed after it was signed")
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def version(apk: bytes) -> str:
    """The version name inside the package, "" when there is none."""
    import io
    import re
    import zipfile
    m = zipfile.ZipFile(io.BytesIO(apk)).read("AndroidManifest.xml")
    found = {x.replace(b"\0", b"").decode() for x in re.findall(rb"(?<![\d.]\0)(?:\d\0){1,3}\.\0(?:\d\0){1,3}\.\0(?:\d\0){1,3}(?!\.\0)", m)} | {x.decode() for x in re.findall(rb"(?<![\d.])\d{1,3}\.\d{1,3}\.\d{1,3}(?![\d.])", m)}
    return found.pop() if len(found) == 1 else ""


def main(a: list) -> int:
    if len(a) == 2 and a[0] == "--check":
        print("signed by", check(Path(a[1]).read_bytes()))
        return 0
    if len(a) != 2:
        print(__doc__)
        return 2
    old, new = KEY.parent / "docs" / "releases" / "bucs-android.apk", not KEY.exists()
    if new and old.exists():                                        # only the very first signing may make a key
        print(f"{KEY.name} is not in {KEY.parent}. Use the one that signed the published app: Android refuses an update from another key.")
        return 1
    key, cert = identity()
    if new:
        print(f"A new key was made: {KEY}. Keep a copy of it in a safe place; without it installed apps can't be updated.")
    out = sign(Path(a[0]).read_bytes(), key, cert)
    who = check(out)
    if old.exists() and check(old.read_bytes()) != who:
        print("The published app was signed with another key. Android would refuse this one as an update, so nothing was written.")
        return 1
    Path(a[1]).write_bytes(out)
    print(f"{a[1]}: {len(out) // 1024} KB, signed by {who}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
