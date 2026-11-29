"""Self-signed TLS certificate for testing the HTTPS proxy (NFR-SEC-005). Use a certificate from a real CA in
production. Usage: python scripts/make-cert.py [hostname ...]   → certs/tls.crt, certs/tls.key"""
import datetime
import ipaddress
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

names = sys.argv[1:] or ["localhost"]
key = ec.generate_private_key(ec.SECP256R1())
san = []
for n in names + ["127.0.0.1"]:
    try:
        san.append(x509.IPAddress(ipaddress.ip_address(n)))
    except ValueError:
        san.append(x509.DNSName(n))
now = datetime.datetime.now(datetime.timezone.utc)
cert = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])]))
        .issuer_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=397)).add_extension(x509.SubjectAlternativeName(san), critical=False)
        .sign(key, hashes.SHA256()))
out = Path(sys.argv[0]).resolve().parent.parent / "certs"
out.mkdir(exist_ok=True)
(out / "tls.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                serialization.NoEncryption()))
(out / "tls.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
print(f"Wrote {out / 'tls.crt'} and {out / 'tls.key'} for {', '.join(names)} (self-signed, testing only)")
